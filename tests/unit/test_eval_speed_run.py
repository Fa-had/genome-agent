import sys
from datetime import UTC, datetime, timedelta

import pytest

from evaluation import speed_run
from evaluation.speed_run import allowed, models, render, step_seconds

START = datetime(2026, 1, 1, tzinfo=UTC)


def _event(second, step, message):
    return {"step": step, "message": message, "created_at": START + timedelta(seconds=second)}


def test_no_order_of_jobs_can_pass_the_request_limit():
    assert allowed(used=0, cold_left=2) == 15
    assert allowed(used=15, cold_left=2) == 0  # the two cold jobs to come may need 30
    assert allowed(used=12, cold_left=2) == 3
    assert allowed(used=44, cold_left=0) == 1
    assert allowed(used=45, cold_left=0) == 0


def test_step_times_and_exact_models_come_from_the_job_events():
    events = [
        _event(0, None, "job started (attempt 1)"),
        _event(1, "annotate", "annotate started"),
        _event(3, "annotate", "Annotating variants: 5 of 9"),
        _event(9, "annotate", "Annotated 9 of 9"),
        _event(9, "explain", "explain started"),
        _event(10, None, "LLM answer from: groq (a/b)"),
        _event(11, None, "LLM answer from: groq (a/b)"),
        _event(11, None, "LLM answer from cache: openrouter (c:free)"),
        _event(12, "explain", "Wrote 2 claims"),
    ]
    assert step_seconds(events) == {"annotate": 8.0, "explain": 3.0}
    assert models(events) == ({"groq (a/b)": 2}, {"openrouter (c:free)": 1})


def test_report_names_the_model_and_a_failed_job_stays_visible():
    run = {
        "variants": 5000, "cache": "cold", "job_id": "j", "state": "failed", "seconds": 12.5,
        "started": "t", "steps": {"annotate": 8.0}, "passed_qc": 10, "cadd": 4, "requests": 3, "request_limit": 0,
        "tokens_in": 7, "tokens_out": 2, "models": {"groq (a/b)": 2}, "cached_models": {},
        "verified": 1, "rejected": 0, "warnings": ["w", "w"],
    }
    text = render([run])
    assert "| 5,000 | cold | 12.5 | 8.0 | - | - | 4 of 10 | failed |" in text
    assert "| 5,000 | cold | 3 | 7 / 2 | groq (a/b): 2 | none | 1 / 0 |" in text
    assert "- 5,000 cold: only 0 AI requests were left for this job" in text
    assert "AI requests in total: 3" in text and "2 warnings\n  - w\n" in text


def test_it_refuses_a_database_that_is_not_for_the_speed_test(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["x", "--database-url", "postgresql://u:p@h/genome"])
    with pytest.raises(SystemExit):
        speed_run.main()
    assert "must end with _speed" in capsys.readouterr().err
