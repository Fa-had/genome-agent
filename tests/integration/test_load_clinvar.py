import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from bio.build import detect_build
from bio.clinvar import load_build
from bio.keys import parse_key
from bio.vcf import parse_vcf
from tests.helpers_clinvar import make_clinvar
from tests.helpers_vcf import row, write_vcf

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture()
def db():
    os.environ["DATABASE_URL"] = URL
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE clinvar_local RESTART IDENTITY")
        yield conn


def count(db, build):
    return db.execute("SELECT count(*) FROM clinvar_local WHERE build = %s", (build,)).fetchone()[0]


def test_load_inserts_small_variants_only(db, tmp_path):
    n = load_build(URL, make_clinvar(tmp_path / "c.vcf"), "GRCh38")
    assert n == count(db, "GRCh38") == 261
    assert (
        db.execute("SELECT count(*) FROM clinvar_local WHERE chrom LIKE 'chr%'").fetchone()[0] == 0
    )
    assert db.execute("SELECT count(*) FROM clinvar_local WHERE chrom = 'MT'").fetchone()[0] == 1


def test_alleles_are_trimmed_like_variant_keys(db, tmp_path):
    src = tmp_path / "c.vcf"
    src.write_text(
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        "7\t100\t42\tGCT\tGC\t.\t.\tCLNSIG=Pathogenic;CLNVC=Deletion;GENEINFO=CFTR:1080\n"
    )
    load_build(URL, src, "GRCh38")
    row = db.execute(
        "SELECT chrom, pos, ref, alt, variation_id, gene FROM clinvar_local"
    ).fetchone()
    assert row == ("7", 101, "CT", "C", "42", "CFTR")  # same as make_key("7", 100, "GCT", "GC")


def test_reload_replaces_one_build_and_keeps_the_other(db, tmp_path):
    src = make_clinvar(tmp_path / "c.vcf")
    load_build(URL, src, "GRCh38")
    load_build(URL, src, "GRCh37")
    load_build(URL, src, "GRCh38", limit=10)  # monthly refresh replaces GRCh38 only
    assert count(db, "GRCh38") == 10
    assert count(db, "GRCh37") == 261


def test_grch37_build_matches_clinvar_record(db, tmp_path):
    # ClinVar Variation ID 15333 (rs334), GRCh37 placement.
    clinvar = tmp_path / "clinvar.vcf"
    clinvar.write_text("11\t5248232\t15333\tT\tA\t.\t.\tCLNVC=single_nucleotide_variant\n")
    load_build(URL, clinvar, "GRCh37")
    parsed = parse_vcf(write_vcf(tmp_path / "input.vcf", [row(chrom="chr11", pos=5248232, ref="T", alt="A")]))
    build = detect_build(parsed.header, parsed.variants, confirmed_build="GRCh37").build
    assert db.execute(
        "SELECT variation_id FROM clinvar_local WHERE (build, chrom, pos, ref, alt) = (%s, %s, %s, %s, %s)",
        (build, *parse_key(parsed.variants[0].key)),
    ).fetchone() == ("15333",)


def test_variants_that_x_and_y_share_are_loaded_on_y_from_the_papu_file(db, tmp_path):
    record = "{}\t{}\t{}\tC\tT\t.\t.\tCLNSIG=Pathogenic;CLNVC=single_nucleotide_variant\n"
    main, papu = tmp_path / "clinvar.vcf", tmp_path / "clinvar_papu.vcf"
    main.write_text(record.format("X", 640_000, 7))
    papu.write_text(record.format("Y", 640_000, 7))
    for _ in range(2):  # a reload replaces both
        assert load_build(URL, main, "GRCh37", papu_path=papu) == 2
    rows = db.execute("SELECT chrom, variation_id, clnsig FROM clinvar_local ORDER BY 1").fetchall()
    assert rows == [("X", "7", "Pathogenic"), ("Y", "7", "Pathogenic")]
