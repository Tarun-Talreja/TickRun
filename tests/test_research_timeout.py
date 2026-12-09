"""On 2026-12-07 one hung ticker ran the job into its 55-minute limit, so the status
file, dashboard rebuild and final commit never happened."""
import subprocess

import research_batch


def test_a_hung_ticker_counts_as_a_failure(monkeypatch, capsys):
    def hang(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(research_batch.subprocess, "run", hang)
    assert research_batch.research_one("AAPL") is False
    assert "AAPL" in capsys.readouterr().out


def test_a_finished_ticker_passes_the_time_limit(monkeypatch):
    seen = {}

    def ok(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(research_batch.subprocess, "run", ok)
    assert research_batch.research_one("AAPL") is True
    assert seen["timeout"] == research_batch.TICKER_TIMEOUT_SECONDS


def test_budget_plus_one_hung_ticker_fits_inside_the_job_limit():
    assert research_batch.RUN_BUDGET_SECONDS + research_batch.TICKER_TIMEOUT_SECONDS <= 40 * 60
