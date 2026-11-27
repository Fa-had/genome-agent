# worker/

Queue loop. Claims jobs from Postgres with SELECT ... FOR UPDATE SKIP LOCKED, runs agents/pipeline.py, heartbeats, resumes after a crash.
