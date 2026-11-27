"""Worker placeholder for T-05: proves the container starts and stays healthy.

T-06 replaces this with the real queue loop (claim jobs with
SELECT ... FOR UPDATE SKIP LOCKED, run agents/pipeline.py, heartbeat, resume).
"""
import time
from pathlib import Path

HEARTBEAT = Path("/tmp/worker_heartbeat")


def main() -> None:
    print("worker started", flush=True)
    while True:
        HEARTBEAT.touch()
        time.sleep(5)


if __name__ == "__main__":
    main()
