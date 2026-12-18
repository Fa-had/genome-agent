"""Exercise Gate 1 through the local frontend proxy with the public demo VCF."""

import argparse
import time
from pathlib import Path
from uuid import uuid4

import httpx

DEMO_VCF = Path(__file__).resolve().parents[1] / "data/sample/demo_grch38.vcf"


def wait_for_report(client: httpx.Client, job_id: str) -> None:
    seen_progress = False
    after = 0
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        progress = client.get(
            f"/api/jobs/{job_id}/events", params={"after": after}
        ).raise_for_status().json()
        for event in progress["events"]:
            print(event["message"], flush=True)
            after = event["id"]
        state = progress["state"]
        if state == "failed":
            raise RuntimeError(f"Demo analysis failed: {progress['error']}")
        if state == "running" and 0 < progress["steps_done"] < progress["steps_total"]:
            seen_progress = True
        if state == "done":
            if not seen_progress or progress["steps_done"] != 8:
                raise RuntimeError("Did not observe live progress through all eight steps")
            return
        time.sleep(2)
    raise RuntimeError("Demo analysis did not finish within 90 seconds")


def smoke(base_url: str) -> None:
    with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as client:
        health = client.get("/api/health").raise_for_status().json()
        if health["status"] != "ok":
            raise RuntimeError("The stack is unhealthy")
        client.post(
            "/api/auth/register",
            json={"email": f"gate1-{uuid4().hex}@example.test", "password": uuid4().hex},
        ).raise_for_status()
        with DEMO_VCF.open("rb") as demo:
            upload = client.post(
                "/api/jobs",
                data={"name": "Gate 1 smoke", "no_patient_data": "true"},
                files={"file": (DEMO_VCF.name, demo, "text/plain")},
            ).raise_for_status()
        if upload.status_code != 202:
            raise RuntimeError(f"Expected upload to return 202, got {upload.status_code}")
        job_id = upload.json()["id"]
        wait_for_report(client, job_id)

        report = client.get(
            f"/api/jobs/{job_id}/report", params={"format": "md"}
        ).raise_for_status()
        expected = ("## QC summary", "| Records in the file | 100 |", "| Passed QC | 90 |",
                    "| Failed QC | 10 |", "Research use only")
        if not report.headers["content-type"].startswith("text/markdown") or not all(
            value in report.text for value in expected
        ):
            raise RuntimeError("Markdown report is missing the expected QC counts or disclaimer")
        print("Gate 1 passed. Uploaded 100 demo variants, 90 passed QC, and downloaded the report.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:3000")
    args = parser.parse_args()
    if httpx.URL(args.base_url).host not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Use a local Compose frontend")
    smoke(args.base_url)


if __name__ == "__main__":
    main()
