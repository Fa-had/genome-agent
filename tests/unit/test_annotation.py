import asyncio
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import URLError
from uuid import uuid4

import pytest
import vcr

from agents import pipeline
from agents.state import PipelineState
from bio import annotation
from bio.annotation import _myvariant, _vep
from tools import myvariant, vep

replay = vcr.VCR(
    cassette_library_dir=str(Path(__file__).parents[1] / "cassettes"),
    record_mode="none",
    match_on=["method", "uri", "body"],
)


@replay.use_cassette("myvariant_grch38.yaml")
def test_myvariant_grch38_batch():
    ids = ["chr11:g.5227002T>A", "chr7:g.140753336A>T"]
    hits = myvariant.annotate(ids, "GRCh38")
    assert set(hits) == set(ids)
    assert hits[ids[0]]["clinvar"]["variant_id"] == 15333
    assert _myvariant(hits[ids[0]]) == {
        "gene": "HBB", "consequence": "missense_variant", "hgvs": "c.20A>T",
        "hgvs_p": "p.Glu7Val",
        "gnomad_af": 0.0126564, "sift": 0.025, "polyphen": 0.001, "cadd": 14.4,
    }


def _effect(gene, effect, transcript, impact="MODIFIER"):
    return {"genename": gene, "effect": effect, "feature_id": transcript, "hgvs_c": f"c.{gene}",
            "putative_impact": impact}


NEAR_NBR2 = _effect("NBR2", "upstream_gene_variant", "NR_003108.2")


@pytest.mark.parametrize("effects, gene", [
    # In a gene goes before near a gene, also if the near one is listed first.
    ([NEAR_NBR2, _effect("BRCA1", "intron_variant", "NM_007294.4")], "BRCA1"),
    ([_effect("BRCA1", "upstream_gene_variant", "NM_007294.4"),
      _effect("NBR2", "intron_variant", "NR_003108.2")], "NBR2"),
    # In two genes: the protein-coding one, then the highest impact.
    ([_effect("TTN-AS1", "intron_variant", "NR_038272.1"),
      _effect("TTN", "missense_variant", "NM_001267550.2", "MODERATE")], "TTN"),
    ([_effect("A", "intron_variant", "NM_1.1"), _effect("B", "stop_gained", "NM_2.1", "HIGH")], "B"),
    # Equal, near genes only, or without the extra fields: the order of SnpEff.
    ([_effect("A", "intron_variant", "NM_1.1"), _effect("B", "intron_variant", "NM_2.1")], "A"),
    (NEAR_NBR2, "NBR2"),
    ([{"genename": "A", "effect": "x"}, {"genename": "B", "effect": "x"}], "A"),
    ([{"effect": "intron_variant"}], None),
])
def test_gene_consequence_and_hgvs_come_from_the_best_effect(effects, gene):
    values = _myvariant({"snpeff": {"ann": effects}})
    assert (values["gene"], values["hgvs"]) in [(gene, f"c.{gene}"), (gene, None)]


@replay.use_cassette("vep_grch38.yaml")
def test_vep_grch38_batch():
    key = "11 5227002 . T A . . ."
    hit = vep.annotate([key], "GRCh38")[key]
    parsed = _vep(hit, "A")
    assert parsed["gene"] == "HBB"
    assert parsed["consequence"] == "missense_variant"
    assert parsed["hgvs"].endswith(":c.20A>T")
    assert parsed["cadd"] == 14.4


def test_the_protein_change_is_kept_from_the_source_that_gave_the_gene(monkeypatch):
    rows = [
        {"id": n, "chrom": "1", "pos": n, "ref": "A", "alt": "G", "variation_id": None,
         "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": None} for n in (1, 2, 3)
    ]
    effect = {**_effect("G1", "missense_variant", "NM_1.1", "MODERATE"), "hgvs_p": "p.Arg175Cys"}
    transcript = {"gene_symbol": "G2", "consequence_terms": ["missense_variant"],
                  "hgvsp": "ENSP1.1:p.Arg9Cys"}
    hits = {
        myvariant: {"chr1:g.1A>G": {"snpeff": {"ann": effect}}},
        vep: {"1 2 . A G . . .": {"transcript_consequences": [transcript]}},
    }
    monkeypatch.setattr(annotation, "cached_call", lambda _store, provider, *_: hits[provider])
    results = annotation._annotate_batch(None, rows, "GRCh38", [], [], MagicMock())
    assert [r["raw"].obj.get("hgvs_p") for r in results] == ["p.Arg175Cys", "ENSP1.1:p.Arg9Cys", None]


@pytest.mark.parametrize("in_vcf, in_myvariant, in_vep, expected", [
    ("rs1", "rs2", ["rs3"], "rs1"),
    (None, "rs2", ["rs3"], "rs2"),
    (None, None, ["COSV9", "rs3"], "rs3"),
    (None, None, ["COSV9"], None),
    (None, None, [], None),
])
def test_rsid_comes_from_the_vcf_then_myvariant_then_vep(
    monkeypatch, in_vcf, in_myvariant, in_vep, expected
):
    row = {"id": 1, "chrom": "1", "pos": 100, "ref": "A", "alt": "G", "variation_id": None,
           "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": in_vcf}
    hits = {
        myvariant: {"chr1:g.100A>G": {"dbsnp": {"rsid": in_myvariant}} if in_myvariant else {}},
        vep: {"1 100 . A G . . .": {"colocated_variants": [{"id": name} for name in in_vep]}},
    }
    monkeypatch.setattr(annotation, "cached_call", lambda _store, provider, *_: hits[provider])
    [result] = annotation._annotate_batch(None, [row], "GRCh38", [], [], MagicMock())
    assert result["raw"].obj == ({"rsid": expected} if expected else {})


def _store(count):
    """A fake store with a job of `count` variants."""
    store = MagicMock()
    store.writing.return_value = store.connect.return_value
    conn = store.connect.return_value.__enter__.return_value
    conn.execute.return_value.fetchall.return_value = [
        {"id": n, "chrom": "1", "pos": n, "ref": "A", "alt": "G", "variation_id": None,
         "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": None}
        for n in range(1, count + 1)
    ]
    return store


def _messages(store):
    return [call.args[2] for call in store.add_event.call_args_list]


@pytest.mark.parametrize("count, first, written", [
    (1371, "160 of 1,371", 9),  # VEP gets 80 at a time, and 80 is less than 10%
    (20_000, "2,000 of 20,000", 9),
    (5, None, 0), (0, None, 0),  # done in one request
])
def test_progress_is_written_about_every_ten_percent(monkeypatch, count, first, written):
    monkeypatch.setattr(annotation, "cached_call", lambda *_: {})
    store = _store(count)
    annotation.annotate_job(store, "job", "GRCh38")
    messages = _messages(store)
    assert len(messages) == written
    assert not first or messages[0] == f"Annotating variants: {first}"


@pytest.mark.parametrize("error, vep_calls", [
    (TimeoutError(), 3), (URLError(TimeoutError()), 3),
    (OSError("refused"), 5),  # fails at once, so it costs no time
])
def test_vep_is_skipped_for_the_rest_of_the_job_after_three_timeouts(
    monkeypatch, error, vep_calls
):
    store = _store(400)  # five VEP batches of 80
    calls = []

    def cached_call(_store, provider, _ids, _build):
        calls.append(provider)
        if provider is annotation.vep:
            raise error
        return {}

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    assert annotation.annotate_job(store, "job", "GRCh38") == (0, 400, 400, 0)  # MyVariant answered
    assert calls.count(annotation.vep) == vep_calls
    steps = [f"Annotating variants: {done} of 400" for done in (80, 160, 240, 320)]
    messages = _messages(store)
    if vep_calls == 3:
        skip_note, total = messages.pop(3), messages.pop()  # at once, and the number at the end
        assert "VEP did not answer 3 times, so it is skipped" in skip_note
        assert "3 timeouts), so 160 variants" in total
    assert messages == steps


@pytest.mark.parametrize("vep_answers, unanswered", [(False, 3), (True, 0)])
def test_variants_that_no_source_answered_for_are_marked(monkeypatch, vep_answers, unanswered):
    def cached_call(_store, provider, ids, _build):
        if provider is annotation.vep and vep_answers:
            return {i: {"most_severe_consequence": "intron_variant"} for i in ids}
        raise URLError(OSError("no internet"))

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    store = _store(3)
    assert annotation.annotate_job(store, "job", "GRCh38") == (0, 3, 3, unanswered)
    cursor = store.writing.return_value.__enter__.return_value.cursor.return_value
    [(_, saved)] = [call.args for call in cursor.__enter__.return_value.executemany.call_args_list]
    marks = [row["raw"].obj.get("gnomad_checked") for row in saved]
    assert marks == [None if vep_answers else False] * 3


def test_only_the_variants_of_a_failed_batch_are_marked(monkeypatch):
    def cached_call(_store, provider, ids, _build):
        if provider is annotation.vep or "chr1:g.1A>G" not in ids:
            raise OSError("refused")
        return {}  # the first 1,000 were looked up and not found

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    store = _store(1200)
    assert annotation.annotate_job(store, "job", "GRCh38") == (0, 1200, 1200, 200)
    cursor = store.writing.return_value.__enter__.return_value.cursor.return_value
    saved = cursor.__enter__.return_value.executemany.call_args.args[1]
    marked = [row["id"] for row in saved if row["raw"].obj.get("gnomad_checked") is False]
    assert marked == list(range(1001, 1201))


@pytest.mark.parametrize("alt, checked", [("G", None), ("AT", False)])
def test_vep_alone_does_not_prove_that_an_indel_is_not_in_gnomad(monkeypatch, alt, checked):
    row = {"id": 1, "chrom": "1", "pos": 100, "ref": "A", "alt": alt, "variation_id": None,
           "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": None}

    def cached_call(_store, provider, ids, _build):
        if provider is annotation.myvariant:
            raise OSError("refused")
        return {ids[0]: {"most_severe_consequence": "intron_variant"}}

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    [result] = annotation._annotate_batch(None, [row], "GRCh38", [], [], MagicMock())
    assert result["raw"].obj.get("gnomad_checked") is checked
    assert result["source"] == "vep"  # answered, so it does not count as unreachable


@pytest.mark.parametrize("asked, unanswered, incomplete, events", [
    (10, 0, False, 0), (10, 5, False, 1), (10, 6, True, 1), (0, 0, False, 0),
])
def test_the_job_is_incomplete_when_more_than_half_got_no_answer(
    monkeypatch, asked, unanswered, incomplete, events
):
    # 20 more variants (old mitochondrial positions) were never asked about: they do not count.
    counts = (0, asked + 20, asked, unanswered)
    monkeypatch.setattr(pipeline, "annotate_job", lambda *_args, **_kwargs: counts)
    found = {"total": 30, "clinvar": 30, "cadd": 30, "has_table": True}
    monkeypatch.setattr(pipeline, "coverage", lambda *_args: found)
    ctx = MagicMock()
    state = PipelineState(job_id=str(uuid4()), file_path="f", build="GRCh38")
    asyncio.run(pipeline.annotate(state, ctx))
    assert state.annotation_incomplete is incomplete
    assert ctx.event.call_count == events


@pytest.mark.parametrize("cadd, warned", [(0, True), (1, False)])
def test_a_job_without_any_cadd_score_warns(monkeypatch, cadd, warned):
    monkeypatch.setattr(pipeline, "annotate_job", lambda *_args, **_kwargs: (30, 30, 30, 0))
    found = {"total": 30, "clinvar": 30, "cadd": cadd, "has_table": True}
    monkeypatch.setattr(pipeline, "coverage", lambda *_args: found)
    ctx = MagicMock()
    state = PipelineState(job_id=str(uuid4()), file_path="f", build="GRCh37")
    asyncio.run(pipeline.annotate(state, ctx))
    assert any("No CADD score" in str(call) for call in ctx.event.call_args_list) is warned
