"""S-01: security checks through the real API routes."""

import gzip
from pathlib import Path

import pytest

from app.api import jobs
from app.core.config import settings
from tests.api.conftest import UPLOAD
from tests.helpers_vcf import COLS, HEADER_META, row

START = gzip.compress(("\n".join([*HEADER_META, COLS, row()]) + "\n").encode())
# Joined gzip parts are one valid file, so a real bomb is quick to build.
BOMBS = {
    "lines": START + gzip.compress(b"\n" * 1_000_000) * 6,
    "bytes": START + gzip.compress(b"##" + b"A" * 900_000 + b"\n") * 600,
}


@pytest.mark.parametrize(("route", "form"), [
    ("/api/jobs", {}),
    ("/api/jobs", {"confirmed_build": "GRCh38"}),  # another code path than without a build
    ("/api/jobs/build-check", {}),
], ids=["upload", "upload-with-build", "build-check"])
@pytest.mark.parametrize("limit", BOMBS)
def test_gzip_bomb_is_refused_and_leaves_nothing_behind(
    user, db, monkeypatch, route, limit, form
):
    def too_slow(*_args, **_kwargs):
        pytest.fail("parsed before the size check: too slow, the website gives up waiting")

    monkeypatch.setattr(jobs, "inspect_build", too_slow)
    monkeypatch.setattr(jobs, "parse_vcf", too_slow)
    bomb = BOMBS[limit]
    assert len(bomb) < 1_000_000  # far below the 50 MB upload limit, so only the unpacked size counts

    r = user.post(route, files={"file": ("bomb.vcf.gz", bomb, "application/gzip")}, data={**UPLOAD, **form})

    error = r.json()["error"]
    assert (r.status_code, error["code"]) == (413, "FILE_TOO_LARGE")
    assert f"{'MB' if limit == 'bytes' else limit} after decompression" in error["message"]
    assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
    assert list(Path(settings.upload_dir).iterdir()) == []
