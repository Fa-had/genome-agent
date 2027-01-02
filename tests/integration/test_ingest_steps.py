"""T-12: the real steps 1-3, the placeholder report, and resume after a crash (needs Postgres)."""
import json
import os
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from agents import pipeline
from agents.state import STEPS
from app.api.jobs import job_out
from bio import annotation
from bio.build import GRCH38_LENGTHS
from tests.helpers_vcf import row, write_vcf
from tools import myvariant
from worker.main import execute, process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
GRCH37_FILE = Path("tests/fixtures/test_grch37.vcf")
CONTIGS = [f"##contig=<ID=chr{c},length={n}>" for c, n in GRCH38_LENGTHS.items()]
META = ["##fileformat=VCFv4.2", "##reference=GRCh38", *CONTIGS, '##FILTER=<ID=PASS,Description="ok">']

# position -> row, and whether it should pass the default QC (PASS, QUAL>=30, DP>=10)
ROWS = [
    (100, row(pos=100), True),
    (200, row(pos=200, flt="LowQual"), False),
    (300, row(pos=300, qual="10"), False),
    (400, row(pos=400, sample="0/1:4"), False),
    (500, row(pos=500, alt="G,T", sample="1/2:30"), True),  # multiallelic: two variants
    (600, row(pos=600, alt="<DEL>"), None),                 # unsupported: skipped, not stored
]


@pytest.fixture()
def db(monkeypatch, offline_annotations):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    os.environ["DATABASE_URL"] = URL
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events, variants, reports RESTART IDENTITY CASCADE")
        yield conn


def new_job(db, path, params=None):
    uid = db.execute(
        "INSERT INTO users (email, password_hash) VALUES ('a@b.c','x') ON CONFLICT (email) DO UPDATE SET email='a@b.c' RETURNING id"
    ).fetchone()[0]
    return db.execute(
        "INSERT INTO jobs (user_id, filename, file_path, params) VALUES (%s,'demo.vcf',%s,%s) RETURNING id",
        (uid, str(path), psycopg.types.json.Jsonb(params or {})),
    ).fetchone()[0]


def job(db, jid):
    return db.execute("SELECT state, step, genome_build, error, state_json, attempts FROM jobs WHERE id=%s", (jid,)).fetchone()


def run(jid_unused=None):
    assert process_one(JobStore(URL), pipeline.run_job) is True


@pytest.fixture()
def demo_job(db, tmp_path):
    return new_job(db, write_vcf(tmp_path / "d.vcf", [r for _, r, _ in ROWS], META))


# ---- steps 1-3 ----------------------------------------------------------------------------------


def test_variants_are_stored_and_qc_flags_match_the_rules(db, demo_job):
    run()
    state, step, build, error, sj, _ = job(db, demo_job)
    assert (state, step, build, error) == ("done", STEPS[-1], "GRCh38", None)
    flags = {p: ok for p, ok in db.execute("SELECT pos, passed_qc FROM variants WHERE job_id=%s", (demo_job,)).fetchall()}
    # 500 appears twice (two alt alleles) and shares one pass/fail flag
    assert flags == {100: True, 200: False, 300: False, 400: False, 500: True}
    assert db.execute("SELECT count(*) FROM variants WHERE job_id=%s", (demo_job,)).fetchone()[0] == 6  # 5 positions, 500 twice
    assert (sj["n_records"], sj["n_variants"], sj["n_passed_qc"]) == (6, 6, 3)
    assert sj["skipped"] == {"symbolic_or_breakend": 1}
    assert sj["qc_fail_reasons"] == {"filter_not_pass": 1, "low_qual": 1, "low_dp": 1}


def test_stored_alleles_are_trimmed_like_variant_keys(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "t.vcf", [row(pos=100, ref="GCT", alt="GC")], META))
    run()
    assert db.execute("SELECT pos, ref, alt FROM variants WHERE job_id=%s", (jid,)).fetchone() == (101, "CT", "C")


def test_rsids_from_the_id_column_reach_the_annotations(db, tmp_path):
    names = ["rs7", "COSV1;rs8", ".", "rs1;rs2"]  # the last one: unclear which rsID is meant
    rows = [row(pos=100 + n, name=name) for n, name in enumerate(names)]
    jid = new_job(db, write_vcf(tmp_path / "t.vcf", rows, META))
    query = ("SELECT a.raw->>'rsid' FROM variants v JOIN annotations a ON a.variant_id = v.id "
             "WHERE v.job_id = %s ORDER BY v.pos")
    expected = [("rs7",), ("rs8",), (None,), (None,)]
    run()
    assert db.execute(query, (jid,)).fetchall() == expected
    pipeline.annotate_job(JobStore(URL), jid, "GRCh38")  # a retry keeps them
    assert db.execute(query, (jid,)).fetchall() == expected


def test_95_percent_of_the_demo_snvs_get_a_gene_and_a_consequence(db, monkeypatch):
    """FR-04 'Done when', on the SNVs that pass QC: only those are annotated."""
    # Real MyVariant answers saved in December 2026, cut down to the gene and consequence fields.
    saved = json.loads(Path("tests/fixtures/demo_myvariant.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(
        myvariant, "annotate", lambda ids, build: {i: saved[i] for i in ids if i in saved})
    # Past the cache in Postgres, which may hold another test's answers for the same file.
    monkeypatch.setattr(
        annotation, "cached_call", lambda store, provider, ids, build: provider.annotate(ids, build))
    jid = new_job(db, Path("data/sample/demo_grch38.vcf"))
    run()
    total, complete = db.execute(
        "SELECT count(*), count(*) FILTER (WHERE a.gene <> '' AND a.consequence <> '') "
        "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
        "WHERE v.job_id = %s AND v.passed_qc AND length(v.ref) = 1 AND length(v.alt) = 1", (jid,)
    ).fetchone()
    assert total == 85
    assert complete / total >= 0.95


def test_duplicate_records_are_stored_once(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "t.vcf", [row(pos=100), row(pos=100, chrom="chr1"), row(pos=101)], META))
    run()
    assert db.execute("SELECT count(*) FROM variants WHERE job_id=%s", (jid,)).fetchone()[0] == 2
    assert job(db, jid)[4]["n_records"] == 3


def test_user_qc_limits_from_the_upload_are_used(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "q.vcf", [r for _, r, _ in ROWS], META), {"qc": {"min_qual": 5, "min_dp": 3, "pass_only": False}})
    run()
    assert job(db, jid)[4]["n_passed_qc"] == 6  # all 6 stored variants pass the loose limits (<DEL> is never stored)


def test_grch37_file_is_detected_and_saved_on_the_job(db):
    jid = new_job(db, GRCH37_FILE.resolve())
    run()
    state, _, build, _, sj, _ = job(db, jid)
    assert (state, build, sj["build_method"], sj["build_assumed"]) == ("done", "GRCh37", "header_lengths", False)
    assert any("GRCh37" in m for (m,) in db.execute("SELECT message FROM job_events WHERE step='detect_build'"))


def test_undecidable_build_is_assumed_grch38_with_a_warning(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "n.vcf", [row(chrom="1", pos=1000)]))  # no contigs, no reference
    run()
    state, _, build, _, sj, _ = job(db, jid)
    assert (state, build, sj["build_assumed"]) == ("done", "GRCh38", True)
    levels = {lvl for (lvl,) in db.execute("SELECT level FROM job_events WHERE step='detect_build'")}
    assert "warning" in levels


@pytest.mark.parametrize(
    "rows,meta,error_start",
    [
        ([row(chrom="scaffold_9")], None, "UNSUPPORTED_BUILD"),
        ([row()], ["##fileformat=VCFv4.2", "##contig=<ID=1,length=195471971>"], "UNSUPPORTED_BUILD"),
        ([row(qual="5")], None, "NO_VARIANTS_PASSED_QC"),
        ([row(alt="<DEL>")], None, "INVALID_VCF"),
    ],
)
def test_problems_fail_the_job_with_a_message_for_the_user(db, tmp_path, rows, meta, error_start):
    jid = new_job(db, write_vcf(tmp_path / "p.vcf", rows, meta))
    run()
    state, _, _, error, _, _ = job(db, jid)
    assert state == "failed" and error.startswith(f"{error_start}: ")
    last = db.execute("SELECT level, message FROM job_events WHERE job_id=%s ORDER BY id DESC LIMIT 1", (jid,)).fetchone()
    assert last == ("error", f"job failed: {error}")


def test_file_that_became_invalid_after_upload_reports_the_line(db, tmp_path):
    bad = write_vcf(tmp_path / "b.vcf", [row(), row(pos="abc")])
    jid = new_job(db, bad)
    run()
    error = job(db, jid)[3]
    assert error.startswith("INVALID_VCF: ") and error.endswith(" (line 5)")


# ---- report --------------------------------------------------------------------------------------------


def test_report_has_the_qc_stats_and_the_disclaimer(db, demo_job):
    run()
    md = db.execute("SELECT markdown FROM reports WHERE job_id=%s", (demo_job,)).fetchone()[0]
    assert "Research use only" in md and "GRCh38" in md
    assert "| Records in the file | 6 |" in md and "| Passed QC | 3 |" in md and "| Failed QC | 3 |" in md
    assert "FILTER is not PASS | 1" in md and "FILTER=PASS, QUAL >= 30, DP >= 10" in md
    assert "Skipped alleles" in md and "## Shortlist" in md


# ---- X-06: crash and resume ---------------------------------------------------------------------------


def test_job_finishes_after_the_worker_dies_mid_job(db, demo_job, monkeypatch):
    """Simulate a hard kill: SystemExit is not caught by the worker, so the job stays 'running'."""
    real_annotate = pipeline.STEP_FUNCS["annotate"]

    async def dies(state, ctx):
        raise SystemExit("worker killed")

    monkeypatch.setitem(pipeline.STEP_FUNCS, "annotate", dies)
    store = JobStore(URL, stale_seconds=1)
    claimed = store.claim_next()
    with pytest.raises(SystemExit):
        execute(claimed, store, pipeline.run_job)

    state, step, _, _, _, attempts = job(db, demo_job)
    assert (state, step, attempts) == ("running", "qc_filter", 1)  # progress through step 3 is saved
    rows_before = db.execute("SELECT count(*) FROM variants WHERE job_id=%s", (demo_job,)).fetchone()[0]

    monkeypatch.setitem(pipeline.STEP_FUNCS, "annotate", real_annotate)  # the restarted worker is healthy
    db.execute("UPDATE jobs SET heartbeat_at = now() - interval '10 seconds' WHERE id=%s", (demo_job,))
    assert process_one(JobStore(URL, worker_id="restarted", stale_seconds=1), pipeline.run_job) is True

    state, step, _, error, _, attempts = job(db, demo_job)
    assert (state, step, error, attempts) == ("done", STEPS[-1], None, 2)
    assert db.execute("SELECT count(*) FROM variants WHERE job_id=%s", (demo_job,)).fetchone()[0] == rows_before  # no duplicates
    msgs = [m for (m,) in db.execute("SELECT message FROM job_events WHERE job_id=%s ORDER BY id", (demo_job,))]
    assert "resuming after step qc_filter" in msgs
    assert msgs.count("read_vcf started") == 1  # steps 1-3 were not run again


def test_steps_can_be_repeated_without_changing_the_result(db, demo_job):
    """What a crash INSIDE a step looks like: the same step runs again from the start."""
    run()
    before = db.execute("SELECT pos, ref, alt, passed_qc FROM variants WHERE job_id=%s ORDER BY pos, alt", (demo_job,)).fetchall()
    db.execute("UPDATE jobs SET state='queued', step=NULL, state_json='{}', attempts=0 WHERE id=%s", (demo_job,))
    run()
    after = db.execute("SELECT pos, ref, alt, passed_qc FROM variants WHERE job_id=%s ORDER BY pos, alt", (demo_job,)).fetchall()
    assert before == after and len(after) == 6


# ---- files like ClinVar's own VCF: no QUAL, FILTER or DP, and NT_ contigs --------------------------------

BARE = {"qual": ".", "flt": ".", "fmt": "GT", "sample": "0/1"}
NO_CHECKS = {"qc": {"min_qual": 0, "min_dp": 0, "pass_only": False}}


def events(db, jid, step):
    return db.execute(
        "SELECT level, message FROM job_events WHERE job_id = %s AND step = %s ORDER BY id", (jid, step)
    ).fetchall()


def test_a_file_without_qual_filter_and_dp_can_be_analysed(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "b.vcf", [row(**BARE)], META), NO_CHECKS)
    run()
    state, _, _, error, sj, _ = job(db, jid)
    assert (state, error, sj["n_passed_qc"]) == ("done", None, 1)
    rule = "FILTER not checked, QUAL not checked, DP not checked"
    assert ("info", f"QC settings: {rule}") in events(db, jid, "qc_filter")
    [(report,)] = db.execute("SELECT markdown FROM reports WHERE job_id = %s", (jid,)).fetchall()
    assert f"QC rule: {rule}" in report


@pytest.mark.parametrize("params, said, not_said", [
    ({}, ["no FILTER and no QUAL and no DP values", "set Min QUAL to 0", "set Min depth (DP) to 0",
          "switch off PASS only", "FILTER=PASS, QUAL >= 30, DP >= 10"], "lower the"),
    ({"qc": {"pass_only": False, "min_dp": 0}}, ["has no QUAL values", "set Min QUAL to 0"], "DP values"),
])
def test_the_qc_error_says_which_values_the_file_does_not_have(db, tmp_path, params, said, not_said):
    jid = new_job(db, write_vcf(tmp_path / "b.vcf", [row(**BARE)], META), params)
    run()
    error = job(db, jid)[3]
    assert error.startswith("NO_VARIANTS_PASSED_QC: ") and all(text in error for text in said)
    assert not_said not in error
    assert any(m.startswith("QC settings: ") for _, m in events(db, jid, "qc_filter"))


def test_variants_on_other_contigs_are_skipped_with_a_warning(db, tmp_path):
    rows = [row(), row(chrom="NT_167222.1", pos=5, alt="G,T"), row(chrom="chr1_KI270706v1_random"),
            row(chrom="NC_000002.12")]
    jid = new_job(db, write_vcf(tmp_path / "n.vcf", rows, META))
    run()
    assert db.execute("SELECT chrom, rank FROM variants WHERE job_id = %s", (jid,)).fetchall() == [("1", 1), ("2", 2)]
    sj = job(db, jid)[4]
    assert (sj["n_variants"], sj["skipped"]) == (2, {"other_contig": 3})
    [message] = [m for level, m in events(db, jid, "read_vcf") if level == "warning"]
    assert message.startswith("Skipped 3 variants") and "NT_167222.1" in message
    [(report,)] = db.execute("SELECT markdown FROM reports WHERE job_id = %s", (jid,)).fetchall()
    assert "on contigs other than chromosomes 1-22, X, Y and MT: 3" in report


def test_a_file_with_only_other_contigs_says_so(db, tmp_path):
    jid = new_job(db, write_vcf(tmp_path / "n.vcf", [row(chrom="NT_167222.1")], META))
    run()
    assert "contigs other than chromosomes" in job(db, jid)[3]


@pytest.mark.parametrize("known, table, missing", [(0, False, True), (0, True, True), (1, True, False)])
def test_a_job_warns_when_almost_no_variant_is_in_clinvar(db, tmp_path, known, table, missing):
    db.execute("DELETE FROM clinvar_local")
    for pos in ([100] if known else []) + ([999] if table else []):
        db.execute(
            "INSERT INTO clinvar_local (build, chrom, pos, ref, alt, variation_id, clnsig) "
            "VALUES ('GRCh38', '1', %s, 'A', 'G', '5', 'Pathogenic')", (pos,))
    jid = new_job(db, write_vcf(tmp_path / "c.vcf", [row(pos=100 + n) for n in range(100)], META))
    run()
    db.execute("DELETE FROM clinvar_local")
    found = [m for level, m in events(db, jid, "annotate") if level == "warning" and "ClinVar" in m]
    assert len(found) == missing
    if missing:
        assert "0 of 100" in found[0]
        assert ("No ClinVar data for GRCh38 is loaded" in found[0]) is not table
    with JobStore(URL).connect() as conn:
        warning = job_out(conn.execute("SELECT * FROM jobs WHERE id = %s", (jid,)).fetchone()).warning
    assert ("saved ClinVar data" in (warning or "")) is missing
    [(report,)] = db.execute("SELECT markdown FROM reports WHERE job_id = %s", (jid,)).fetchall()
    assert ("Almost no variant was found in the saved ClinVar data" in report) is missing
