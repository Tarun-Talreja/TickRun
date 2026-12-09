#!/usr/bin/env python3
"""
scripts/research_batch.py — Run daily LLM research on the highest-priority names.

Re-researches candidates that are any of:
  - Rated under older logic (rating_version < RATING_VERSION), whatever the verdict
  - Stale (older than STALE_DAYS, or PASS_STALE_DAYS for a PASS)
  - Showing a fresh pullback alert (drawdown <= ALERT_THRESHOLD)

Uses research_ticker.py's provider logic (NVIDIA NIM free by default).
Skips index benchmarks. Caps the run to MAX_PER_RUN
tickers so the daily job stays within free-tier rate limits.

Usage:
    export NVIDIA_API_KEY=nvapi-...
    python3 scripts/research_batch.py
    python3 scripts/research_batch.py --max 5
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

SCRIPT_DIR     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCHLIST_PATH = os.path.join(SCRIPT_DIR, "data", "watchlist.json")
QUOTES_PATH    = os.path.join(SCRIPT_DIR, "data", "quotes_cache.json")
RESEARCH_SCRIPT = os.path.join(SCRIPT_DIR, "scripts", "research_ticker.py")
STATUS_PATH     = os.path.join(SCRIPT_DIR, "data", "research_status.json")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bear_check import RATING_VERSION
from rating_move import big_move

STALE_DAYS      = 7      # re-research if older than this
PASS_STALE_DAYS = 30     # a PASS gets a slower second look, or it stays PASS forever
ALERT_THRESHOLD = -20.0  # drawdown that forces a re-research
DIP_GAP_DAYS    = 3      # ...but no more often than this, or a selloff keeps
                         # re-researching the same names and stale ones never run
REPORT_LAG      = timedelta(hours=6)   # give the headlines time to appear
MAX_PER_RUN     = 8      # cap per run to respect free-tier limits
# Stop STARTING tickers after this long. One ticker can take ~15 min when every
# model times out (5 models x 90s, research + bear check), and on 2026-11-04 a
# slow free tier ran into the job timeout, which cancelled the dashboard rebuild
# and final commit too. Leftover tickers stay stale and lead tomorrow's queue.
RUN_BUDGET_SECONDS = 20 * 60
# One ticker with every model down costs ~7 minutes. On 2026-11-06 at midday the
# free tier failed 3 in a row and landed nothing, so stop early and leave the
# queue for the next overnight run.
MAX_FAILS_IN_A_ROW = 2
# The budget above is only checked between tickers. This ends one that hangs, so the
# status file, dashboard rebuild and commit still run.
TICKER_TIMEOUT_SECONDS = 15 * 60

# Index/benchmark ETFs are tracked for context, not as buy candidates —
# spending a research slot on them starves real names in the queue.
SKIP_TICKERS = {"SPY", "QQQ", "VTI", "VOO", "DIA", "IWM"}


def has_new_results(c: dict, quote: dict, now: datetime) -> bool:
    """Results came out after this rating: its earnings date passed, or a new quarter landed."""
    earnings, rated_on = c.get("rated_next_earnings"), c.get("last_researched")
    if earnings and rated_on:
        reported = datetime.fromtimestamp(earnings, tz=timezone.utc)
        if reported.strftime("%Y-%m-%d") >= rated_on and now >= reported + REPORT_LAG:
            return True
    rated, latest = c.get("rated_quarter_end"), quote.get("latest_quarter_end")
    return bool(rated and latest and latest > rated)


def models_look_down(fails_in_a_row: int) -> bool:
    return fails_in_a_row >= MAX_FAILS_IN_A_ROW


def _days_since(date_str: str | None) -> int:
    if not date_str:
        return 9999
    try:
        d = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - d).days
    except ValueError:
        return 9999


def _select_tickers(max_n: int) -> list[str]:
    with open(WATCHLIST_PATH) as f:
        wl = json.load(f)
    quotes = {}
    if os.path.exists(QUOTES_PATH):
        with open(QUOTES_PATH) as f:
            quotes = json.load(f).get("tickers", {})

    scored = []
    for c in wl.get("candidates", []):
        ticker = c.get("ticker", "")
        verdict = c.get("verdict", "")
        if ticker.startswith("^") or ticker in SKIP_TICKERS:
            continue

        drawdown = quotes.get(ticker, {}).get("drawdown_from_high")
        stale_days = _days_since(c.get("last_researched"))

        # A candidate can carry a last_researched date + thesis that were
        # written by hand (in conversation) rather than by this pipeline —
        # those have no research_file and were never actually grounded in
        # live fundamentals/news. Without this check, +100 for RESEARCH-WORTHY
        # let the same handful of names win every run forever, starving the
        # 32 names that had never been through research_ticker.py at all.
        never_pipeline_researched = not c.get("research_file")

        # Priority score: bigger = more urgent. Never-researched names always
        # outrank everything else so the backlog actually drains.
        old_logic = c.get("rating_version", 0) < RATING_VERSION

        new_results = has_new_results(c, quotes.get(ticker, {}), datetime.now(timezone.utc))

        moved = big_move(c, quotes.get(ticker, {})) is not None

        score = 0
        if moved:
            score += 120
        if new_results:
            score += 150
        if never_pipeline_researched:
            score += 1000
        if old_logic:
            score += 500
            # Most likely to be wrong: held back or flagged by the older logic.
            if c.get("bear_downgraded") or verdict == "RED FLAG":
                score += 200
        if verdict == "RESEARCH-WORTHY":
            score += 100
        dipping = (drawdown is not None and drawdown <= ALERT_THRESHOLD
                   and stale_days >= DIP_GAP_DAYS)
        if dipping:
            score += 50
        score += min(stale_days, 30)   # staleness adds up to 30

        if verdict == "PASS":
            due = stale_days >= PASS_STALE_DAYS
        else:
            due = stale_days >= STALE_DAYS or dipping
        if never_pipeline_researched or old_logic or due or new_results or moved:
            scored.append((score, ticker))

    scored.sort(reverse=True)
    return [t for _, t in scored[:max_n]]


def _in_ci() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def _git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=SCRIPT_DIR, capture_output=True, text=True)


def _commit_and_push_one(ticker: str, filename: str) -> bool:
    """Commit + push this ticker's result immediately.

    Why per-ticker rather than once at the end: a 12-ticker batch was cancelled
    at the 35-minute workflow timeout with every ticker successfully researched
    and NONE of it landed, because the single end-of-run commit never got a
    chance to execute. Real LLM cost, real time, zero output. Committing after
    each ticker means a timeout can only ever cost the ONE ticker in flight,
    never the tickers already finished.

    Only runs in CI (GITHUB_ACTIONS=true) — local/manual runs should not be
    silently pushing to the repo.
    """
    _git("add", "data/watchlist.json", f"output/research/{filename}")
    if _git("diff", "--cached", "--quiet").returncode == 0:
        return True   # nothing changed (e.g. --save-only path) — not an error

    commit = _git("commit", "-m", f"Auto: research {ticker}")
    if commit.returncode != 0:
        print(f"   ⚠ commit failed for {ticker}: {commit.stderr.strip()[:200]}")
        return False

    for attempt in range(3):
        pull = _git("pull", "--rebase", "--autostash", "origin", "main")
        if pull.returncode != 0:
            print(f"   ⚠ pull --rebase failed for {ticker} (attempt {attempt+1}): {pull.stderr.strip()[:200]}")
            time.sleep(3)
            continue
        push = _git("push", "origin", "main")
        if push.returncode == 0:
            return True
        print(f"   ⚠ push failed for {ticker} (attempt {attempt+1}): {push.stderr.strip()[:200]}")
        time.sleep(3)

    print(f"   ⚠ could not land {ticker}'s research after retries — continuing to next ticker")
    return False


def write_status(*, attempted: int, landed: list, failures: list) -> None:
    """Record every run, including one with nothing due, so health can tell it ran."""
    with open(STATUS_PATH, "w") as f:
        json.dump({
            "ran_at":    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "attempted": attempted,
            "landed":    len(landed),
            "failed":    failures,
        }, f, indent=2)


def research_one(ticker: str) -> bool:
    try:
        result = subprocess.run([sys.executable, RESEARCH_SCRIPT, ticker],
                                cwd=SCRIPT_DIR, timeout=TICKER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        print(f"   ⚠ {ticker} took over {TICKER_TIMEOUT_SECONDS // 60} minutes — stopped it")
        return False
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=MAX_PER_RUN,
                        help=f"Max tickers to research (default {MAX_PER_RUN})")
    parser.add_argument("--tickers", default="",
                        help="Comma-separated tickers to research instead of the queue")
    args = parser.parse_args()

    if not (os.environ.get("NVIDIA_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")):
        print("⚠ No NVIDIA_API_KEY or ANTHROPIC_API_KEY set — skipping daily research.")
        # In CI a missing key means the secret is broken — that must show red,
        # not quietly skip research forever. Locally it's just "not configured".
        sys.exit(1 if _in_ci() else 0)

    requested = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    tickers = requested or _select_tickers(args.max)
    if not tickers:
        print("✅ No tickers need re-research today.")
        write_status(attempted=0, landed=[], failures=[])
        sys.exit(0)

    incremental = _in_ci()
    if incremental:
        _git("config", "user.name", "github-actions[bot]")
        _git("config", "user.email", "github-actions[bot]@users.noreply.github.com")
        print("🔒 Incremental commit mode ON — each ticker lands as soon as it finishes.\n")

    print(f"🔬 Daily research queue ({len(tickers)}): {', '.join(tickers)}\n")
    failures, landed, fails_in_a_row = [], [], 0
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    started = time.monotonic()
    for i, ticker in enumerate(tickers):
        if time.monotonic() - started > RUN_BUDGET_SECONDS:
            print(f"⏱ Time budget reached — leaving for next run: {', '.join(tickers[i:])}")
            tickers = tickers[:i]
            break
        if models_look_down(fails_in_a_row):
            print(f"🛑 {fails_in_a_row} failures in a row — leaving for next run: {', '.join(tickers[i:])}")
            tickers = tickers[:i]
            break
        print(f"── {ticker} " + "─" * 40)
        if not research_one(ticker):
            failures.append(ticker)
            fails_in_a_row += 1
            # A short pause after a failure — back-to-back-to-back API errors
            # in one batch (InternalServerError/APITimeoutError on 4 of 6
            # tickers) look like the free tier under momentary load; giving it
            # a few seconds before hammering it again costs little and may
            # avoid compounding the same failure across the rest of the queue.
            time.sleep(5)
            continue
        fails_in_a_row = 0
        if incremental:
            filename = f"{ticker}_{today}.md"
            if _commit_and_push_one(ticker, filename):
                landed.append(ticker)
        else:
            landed.append(ticker)

    print(f"\n✅ Researched {len(tickers) - len(failures)}/{len(tickers)} tickers.")
    if incremental:
        print(f"   Landed (committed+pushed): {len(landed)}/{len(tickers)}")
    if failures:
        print(f"⚠ Failed: {', '.join(failures)}")

    write_status(attempted=len(tickers), landed=landed, failures=failures)

    if incremental and len(landed) * 2 < len(tickers):
        print(f"::warning::Only {len(landed)}/{len(tickers)} tickers landed — check the model chain.")

    # Exit non-zero when NOTHING succeeded. This used to always exit 0, so when
    # NVIDIA retired our models (2026-08-26) every run researched 0/8 tickers
    # behind a green check for ~10 weeks. One bad ticker is noise; zero landed
    # means the pipeline itself is broken and someone needs to look.
    if not landed:
        print("❌ No research landed this run — failing so the workflow shows red.")
        sys.exit(1)


if __name__ == "__main__":
    main()
