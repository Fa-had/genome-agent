import csv
import uuid

import pytest
from psycopg.types.json import Jsonb

from app.api.variants import CSV_COLUMNS, _csv_cell
from tests.api.conftest import UPLOAD, make_client, upload, vcf_bytes


def test_variants_filters_sort_detail_and_stats(user, db):
    job = upload(user, vcf_bytes()).json()["id"]
    base = f"/api/jobs/{job}"
    assert user.get(f"{base}/stats").json()["passed_qc"] == 0
    variants = db.execute(
        """
        INSERT INTO variants (job_id, chrom, pos, ref, alt, passed_qc, shortlisted, rank, priority_score)
        VALUES (%s, '1', 10, 'A', 'G', true, true, 1, 8),
               (%s, '2', 20, 'C', 'A', true, false, null, 2),
               (%s, 'alt_contig', 30, 'A', 'AT', true, false, null, null),
               (%s, '3', 40, 'C', 'T', false, false, null, null)
        RETURNING id
    """,
        (job,) * 4,
    ).fetchall()
    selected = str(variants[0][0])
    db.execute(
        """
        INSERT INTO annotations (variant_id, gene, consequence, clinvar_sig, gnomad_af)
        VALUES (%s, 'HBB', 'missense_variant&splice_region_variant', 'Pathogenic', 0.001),
               (%s, 'EXAMPLE', 'intron_variant', 'Benign', 0.1)
    """,
        (variants[0][0], variants[1][0]),
    )

    filters = {
        "gene": "hbb",
        "chrom": "chr1",
        "consequence": "missense_variant",
        "clinvar_sig": "pathogenic",
        "max_af": 0.01,
        "shortlisted": True,
    }
    response = user.get(f"{base}/variants", params=filters).json()
    assert response["total"] == 1 and response["items"][0]["id"] == selected
    assert response["disclaimer"] == "Research use only"
    params = {"sort": "score", "order": "desc", "page_size": 1, "page": 2}
    page = user.get(f"{base}/variants", params=params).json()
    assert page["total"] == 3 and page["items"][0]["pos"] == 20
    assert user.get(f"{base}/variants", params={**params, "page": 4}).json()["items"] == []
    assert user.get(f"{base}/variants?include_failed_qc=true").json()["total"] == 4
    assert user.get(f"{base}/variants?sort=unknown").status_code == 422
    assert user.get(f"{base}/variants/{selected}").json()["gene"] == "HBB"

    stats = user.get(f"{base}/stats").json()
    assert (stats["total_variants"], stats["passed_qc"], stats["shortlisted"]) == (4, 3, 1)
    assert (stats["transitions"], stats["transversions"], stats["ti_tv_ratio"]) == (1, 1, 1)
    assert stats["by_af"] == {"0.1–<1%": 1, "≥5%": 1, "unknown": 1}
    assert sum(stats["by_consequence"].values()) == page["total"]
    assert sum(chrom["count"] for chrom in stats["by_chromosome"].values()) == page["total"]
    assert [variant["id"] for variant in stats["top_variants"]] == [selected]
    assert (stats["paper_genes"], stats["explain_top"]) == ([], 10)
    assert stats["skipped_contigs"] == 0
    assert stats["qc"] == {"pass_only": True, "min_qual": 30, "min_dp": 10}  # the defaults
    limits = {"pass_only": False, "min_qual": 12.5, "min_dp": 3}
    for column in ("params", "state_json"):  # as uploaded, then as the worker saved it
        db.execute("UPDATE jobs SET params = '{}', state_json = '{}' WHERE id = %s", (job,))
        db.execute(f"UPDATE jobs SET {column} = %s WHERE id = %s", (Jsonb({"qc": limits}), job))
        assert user.get(f"{base}/stats").json()["qc"] == limits
    db.execute("UPDATE jobs SET state_json = %s WHERE id = %s", (Jsonb({"skipped": {"other_contig": 25}}), job))
    assert user.get(f"{base}/stats").json()["skipped_contigs"] == 25
    paper = db.execute(
        "INSERT INTO papers (pmid) VALUES ('99000001') "
        "ON CONFLICT (pmid) DO UPDATE SET pmid = EXCLUDED.pmid RETURNING id"
    ).fetchone()[0]
    db.execute("INSERT INTO variant_papers (variant_id, paper_id) VALUES (%s, %s)", (selected, paper))
    assert user.get(f"{base}/stats").json()["paper_genes"] == ["HBB"]

    other_job = upload(user, vcf_bytes()).json()["id"]
    assert user.get(f"/api/jobs/{other_job}/variants/{selected}").status_code == 404
    assert user.get(f"{base}/variants/{uuid.uuid4()}").status_code == 404
    with make_client() as outsider:
        for path in ("/variants", f"/variants/{selected}", "/stats"):
            denied = outsider.get(base + path)
            assert denied.status_code == 403 and denied.json()["error"]["code"] == "NOT_OWNER"


def test_csv_export_of_a_finished_job(user, db):
    job = user.post(
        "/api/jobs", files={"file": ("demo.vcf", vcf_bytes(), "text/plain")},
        data={**UPLOAD, "name": "My run #1"},
    ).json()["id"]
    url = f"/api/jobs/{job}/variants.csv"
    unfinished = user.get(url)
    assert unfinished.status_code == 404 and unfinished.json()["error"]["code"] == "NOT_FOUND"

    variants = db.execute(
        """
        INSERT INTO variants
            (job_id, chrom, pos, ref, alt, passed_qc, rank, priority_score, score_breakdown)
        VALUES (%s, '1', 10, 'A', '-', true, 2, 3, null),
               (%s, '2', 20, 'C', 'A', true, 1, 8, '{"cadd": 2, "clinvar": 6}'),
               (%s, '3', 30, 'C', 'T', false, null, null, null)
        RETURNING id
    """,
        (job,) * 3,
    ).fetchall()
    db.execute(
        "INSERT INTO annotations (variant_id, gene, consequence, gnomad_af, clinvar_sig, "
        "clinvar_id, cadd) VALUES (%s, '=1+1', 'missense_variant', 0.001, 'Pathogenic', '123', 25.5)",
        (variants[1][0],),
    )
    db.execute("UPDATE jobs SET state = 'done' WHERE id = %s", (job,))

    response = user.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="My_run_1-variants.csv"'
    first, header, *rows = csv.reader(response.text.splitlines())
    assert first == ["Research use only. Not a diagnostic tool."]
    assert header == list(CSV_COLUMNS)
    # Score order, no failed-QC row, formula made safe, "-" allele kept, empty cells for no value.
    assert rows == [
        ["1", "8", "'=1+1", "2", "20", "C", "A", "missense_variant", "0.001", "Pathogenic",
         "123", "25.5", "cadd 2, clinvar 6"],
        ["2", "3", "", "1", "10", "A", "-", "", "", "", "", "", ""],
    ]
    assert "None" not in response.text

    with make_client() as outsider:
        denied = outsider.get(url)
        assert denied.status_code == 403 and denied.json()["error"]["code"] == "NOT_OWNER"
    assert user.get(f"/api/jobs/{uuid.uuid4()}/variants.csv").status_code == 404
    user.cookies.clear()
    assert user.get(url).status_code == 401


@pytest.mark.parametrize("value, expected", [
    ("=1+1", "'=1+1"), ("+1", "'+1"), ("-A", "'-A"), ("@x", "'@x"),
    ("-", "-"), ("BRCA1", "BRCA1"), (None, ""),
    (-2.5, -2.5), (-3, -3), (8.0, 8), (0.00001, 0.00001),
])
def test_csv_cell_makes_formulas_safe_but_keeps_real_data(value, expected):
    assert _csv_cell(value) == expected
