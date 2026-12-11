import uuid

from tests.api.conftest import make_client, upload, vcf_bytes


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

    other_job = upload(user, vcf_bytes()).json()["id"]
    assert user.get(f"/api/jobs/{other_job}/variants/{selected}").status_code == 404
    assert user.get(f"{base}/variants/{uuid.uuid4()}").status_code == 404
    with make_client() as outsider:
        for path in ("/variants", f"/variants/{selected}", "/stats"):
            denied = outsider.get(base + path)
            assert denied.status_code == 403 and denied.json()["error"]["code"] == "NOT_OWNER"
