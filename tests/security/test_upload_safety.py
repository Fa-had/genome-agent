"""X-04: upload safety. The SRS 'Done when' is: test_gzip_bomb_rejected passes."""

import gzip

import pytest

from app.core.config import Settings, settings
from bio.vcf import VcfError, check_upload_file, parse_vcf
from tests.helpers_vcf import COLS, HEADER_META, row


def vcf_text(n_rows: int, same_row: bool = False) -> bytes:
    rows = [row(pos=1 if same_row else i + 1) for i in range(n_rows)]
    return ("\n".join([*HEADER_META, COLS, *rows]) + "\n").encode()


def test_gzip_bomb_rejected(tmp_path):
    """A tiny .vcf.gz that expands to far more lines than allowed is stopped, not fully read."""
    bomb = tmp_path / "bomb.vcf.gz"
    bomb.write_bytes(gzip.compress(vcf_text(50_000, same_row=True)))
    assert bomb.stat().st_size < 20_000  # tiny on disk, 2.5 MB of text inside
    with pytest.raises(VcfError) as e:
        parse_vcf(bomb, max_lines=1_000)
    assert e.value.code == "FILE_TOO_LARGE"


def test_decompressed_size_limit(tmp_path):
    big = tmp_path / "big.vcf.gz"
    big.write_bytes(gzip.compress(vcf_text(20_000)))
    with pytest.raises(VcfError) as e:
        parse_vcf(big, max_bytes=100_000)
    assert e.value.code == "FILE_TOO_LARGE"


def test_single_giant_line_cannot_exhaust_memory(tmp_path):
    p = tmp_path / "line.vcf.gz"
    p.write_bytes(gzip.compress(b"##fileformat=VCFv4.2\n" + b"A" * 3_000_000 + b"\n"))
    with pytest.raises(VcfError) as e:
        parse_vcf(p)
    assert e.value.code == "INVALID_VCF" and "longer than" in e.value.message


def test_truncated_gzip_is_invalid_vcf(tmp_path):
    p = tmp_path / "cut.vcf.gz"
    p.write_bytes(gzip.compress(vcf_text(2_000))[:-40])
    with pytest.raises(VcfError) as e:
        parse_vcf(p)
    assert e.value.code == "INVALID_VCF"


@pytest.mark.parametrize(("name", "srs_limit", "low"), [
    ("max_decompressed_mb", 500, 0.001), ("max_decompressed_lines", 5_000_000, 5),
])
def test_default_limits_are_the_srs_limits_and_the_settings_decide(tmp_path, monkeypatch, name, srs_limit, low):
    assert Settings.model_fields[name].default == srs_limit
    p = tmp_path / "a.vcf.gz"
    p.write_bytes(gzip.compress(vcf_text(100)))
    assert parse_vcf(p).n_records == 100
    monkeypatch.setattr(settings, name, low)
    with pytest.raises(VcfError) as e:
        parse_vcf(p)
    assert e.value.code == "FILE_TOO_LARGE"


def test_extension_and_header_must_match(tmp_path):
    p = tmp_path / "x.vcf.gz"
    p.write_bytes(vcf_text(3))  # plain text pretending to be gzip
    with pytest.raises(VcfError, match="not gzip"):
        check_upload_file(p, "x.vcf.gz")
