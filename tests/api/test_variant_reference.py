from urllib.error import URLError

import pytest

from tests.api.conftest import make_client, upload, vcf_bytes
from tools import ucsc

DNA = "A" * 50 + "C" + "G" * 50


@pytest.fixture()
def calls(monkeypatch):
    """A fake UCSC. The list holds what was asked."""
    asked = []
    monkeypatch.setattr(ucsc, "sequence", lambda *place: asked.append(place) or DNA)
    return asked


@pytest.fixture()
def add(user, db):
    """Add a variant to a new job and return the URL of its reference DNA."""
    db.execute("DELETE FROM api_cache WHERE key LIKE 'ucsc:%'")
    job = upload(user, vcf_bytes()).json()["id"]

    def _add(chrom, pos, ref, build="GRCh38"):
        db.execute("UPDATE jobs SET genome_build = %s WHERE id = %s", (build, job))
        variant = db.execute(
            "INSERT INTO variants (job_id, chrom, pos, ref, alt) VALUES (%s, %s, %s, %s, 'T') "
            "RETURNING id",
            (job, chrom, pos, ref),
        ).fetchone()[0]
        return f"/api/jobs/{job}/variants/{variant}/reference"

    yield _add
    db.execute("DELETE FROM api_cache WHERE key LIKE 'ucsc:%'")


def test_a_demo_variant_needs_no_internet(user, add, calls):
    body = user.get(add("1", 5864050, "C")).json()
    assert (body["genome_build"], body["chrom"], body["chrom_length"]) == ("GRCh38", "1", 248956422)
    assert (body["start"], body["end"], body["dna"][50]) == (5864000, 5864100, "C")
    assert calls == []


def test_other_variants_come_from_ucsc_once(user, add, calls):
    url = add("2", 1000, "C", "GRCh37")
    first = user.get(url)
    assert first.status_code == 200 and first.json()["dna"] == DNA
    assert user.get(url).json() == first.json()
    assert calls == [("GRCh37", "2", 950, 1050)]  # only the place, and the second one was cached


def test_no_wrong_dna_and_no_place_outside_the_genome(user, add, calls):
    assert user.get(add("2", 1000, "T")).status_code == 404  # the fake DNA has C there
    asked = len(calls)
    for place in [("alt_contig", 10, "C"), ("2", 999_999_999, "C"), ("2", 1000, "C", None)]:
        assert user.get(add(*place)).json()["error"]["code"] == "NOT_FOUND"
    assert len(calls) == asked


def test_ucsc_out_of_reach_is_a_clear_error_and_is_not_saved(user, add, monkeypatch):
    def offline(*_):
        raise URLError("no internet")

    monkeypatch.setattr(ucsc, "sequence", offline)
    url = add("2", 1000, "C")
    reply = user.get(url)
    assert (reply.status_code, reply.json()["error"]["code"]) == (503, "REFERENCE_UNAVAILABLE")
    monkeypatch.setattr(ucsc, "sequence", lambda *_: DNA)
    assert user.get(url).status_code == 200


def test_only_the_owner_gets_the_dna(user, add, calls):
    url = add("2", 1000, "C")
    assert make_client("b@example.com").get(url).json()["error"]["code"] == "NOT_OWNER"
    missing = url.replace(url.split("/")[-2], "00000000-0000-4000-8000-000000000000")
    assert user.get(missing).status_code == 404
    assert calls == []
