# Plan: a position sizer and a market-drop check (for review, nothing built)

Written 2026-12-13. Source of the two ideas: https://github.com/tradermonty/claude-trading-skills (MIT license, ~10.9k stars, active).

## 1. What the open-source project actually has

I read the skill descriptions (SKILL.md files), not their code.

| Idea you named | Their skill | What it needs | Fits TickRun? |
|---|---|---|---|
| Position sizer | `position-sizer` (stdlib only, no keys) | Three methods: fixed-fraction (needs a **stop price**), ATR (needs a **stop distance**), Kelly (needs **win rate and average win/loss**) | Not as written. TickRun dropped stop-losses on 2026-11-24, and there is no trade history for Kelly (the formula backtest failed). Borrow the **caps** idea (max position %, max sector %), not the methods. |
| Pause during a big drawdown | `drawdown-circuit-breaker` | Your own **realized P&L** and losing streaks (2% daily, 5% weekly, 8% monthly) | No. It looks at your trades, not the market. With $0 held it would always say "allowed". |
| (the market-wide version) | `exposure-coach`, `market-top-detector` | FMP API key plus 8 upstream reports | No. Not zero-cost, not simple. |

So both ideas are rebuilt in TickRun's own style from data it already has. No code is copied; nothing from the repo is run or installed. If any code were ever ported, the MIT notice would be kept.

## 2. Principles this must follow (from how TickRun works now)
- Code computes, nothing is written by a model. Every number can be re-derived from saved data.
- It states facts and rule arithmetic and changes nothing in the plan. `plan_review.py` "suggests no trade". So the sizer shows **room under your own rules**, not "buy $X".
- Rules live in `data/portfolio.json` next to the existing ones, so you change them in one place.
- No new paid service, no new key, no model calls. Runs in the existing GitHub workflows (free on a public repo).
- One branch and one pull request per change.

## 3. Idea A: position sizer ("room under your rules")

**What you'd see:** on the Plan page, a table with one row per pick: how much the plan has for it now, the most your rules allow, and a starting amount, each with the reason.

**Method (all simple arithmetic):**
1. **Ceiling per pick** = `max_single_position_pct` (15%) of the plan total ($14,000) = **$2,100**.
2. **Linked picks share one ceiling** (`count_linked_together`, groups from the existing `plan_review.py`). Today VST and CEG are linked (correlation 0.79), so together they get $2,100, not $4,200.
3. **Starting amount**: split the thematic bucket (35% = $4,900) by **inverse volatility**, so a steadier stock gets more than a jumpy one, then clip to the ceilings and give any excess back to the others, then to cash.
4. Round to $10. Show the volatility and the reason on every row.

**Illustration with today's data (read-only run on 2026-12-13, 104 weeks of returns):**

| Pick | Yearly volatility | Share of the $4,900 bucket | Plan's hand-set amount |
|---|---|---|---|
| MSFT | 32% | ~$1,830 | $1,200 |
| VST | 49% | ~$1,190 | $1,500 |
| CEG | 53% | ~$1,100 | $1,500 |
| RDDT | 75% | ~$780 | $700 |

VST + CEG would be ~$2,300 together, above the $2,100 shared ceiling, so about $200 is trimmed from the pair. (The plan's hand-set amounts put the pair at $3,000, which is the existing "act like one bet" conflict.) These are illustrations of the method, not a recommendation. The picks themselves are still marked undecided.

**Data needed:** nothing new. `plan_review.py` already downloads five years of prices for the picks and the core fund to get correlations. I'd have it also save each pick's volatility into `data/plan_review.json`.

**Changes:**
- `scripts/plan_review.py`: also output `vol` per pick (about 5 lines).
- `scripts/position_room.py` (new, about 80 lines): reads `portfolio.json` and `plan_review.json`, writes `data/position_room.json`.
- `scripts/build_dashboard.py`: add a `position_room` key and a health stage.
- `index.html` (`renderPlan`): the table. No change to the Home summary.
- `.github/workflows/valuation.yml`: run it after `plan_review.py`; add the output file to the commit list.
- `tests/test_position_room.py`: ceiling, linked groups, inverse-volatility split, clipping and redistribution, a pick with too little history (fall back to equal weight), no picks, picks that don't add to the bucket.

**Not doing:** Kelly (no win rate exists), ATR or stop-based sizing (no stops), a "buy this many shares" output.

**Cost:** $0.

## 4. Idea B: market-drop check

**What you'd see:** a status on Home and the Plan page: NORMAL, CAUTION or PAUSED, with the S&P 500's drop from its 52-week high and the line that decides it. When PAUSED, new single-stock picks are flagged "paused by your market rule" instead of "buy-ready". Nothing is sold or hidden.

**Data needed:** nothing new. `quotes_cache.json` already has SPY and VTI `drawdown_from_high`, refreshed during market hours by the market relay (`market_tick.yml` / `market_loop.yml`).

**Proposed rule (numbers in `portfolio.json` rules, yours to change):**
- CAUTION at 10% below the high (a "correction"), a label only.
- PAUSED at 20% below the high (the usual "bear market" line). Resume once it recovers to 15%, so it doesn't flip on and off around one number. That needs one small state file, `data/market_check.json`, holding the last state.
- If SPY's quote is missing or stale, the status is **UNKNOWN** and nothing is paused on a guess.
- **The core fund (VTI) is never paused.** Only new single-stock picks are.

**Why those lines (read-only run on 2026-12-13, 5 years of SPY):** SPY is 9.5-9.8% below its high today, right at the first line. Over five years it was 10% or more below its high on **24%** of days, and 20% or more on **3%** of days (worst: -24.5%). A pause at 10% would often be on; a pause at 20% would rarely be on.

**Honest caution for the reviewer:** the plan is built around buying dips (VST -31%, CEG -40%, MSFT -21% from their highs). A rule that pauses buying during a market drop works against that, and there's no proof it helps. Pausing can mean buying later at higher prices. It's your call, so the plan below has an option to make it a label only.

**Changes:**
- `scripts/market_check.py` (new, about 50 lines): reads the quotes and the previous state, writes `data/market_check.json`.
- `data/portfolio.json`: rules `market_caution_pct`, `market_pause_pct`, `market_resume_pct`.
- `scripts/build_dashboard.py`: add `market_check`; mark picks as paused.
- `index.html`: the status line and the paused flag.
- The workflow that refreshes quotes (`market_tick.yml`, with `daily.yml` as the twice-an-hour backup): run it right after the quote refresh and add `data/market_check.json` to that workflow's commit list. I'll confirm the exact one when building.
- `tests/test_market_check.py`: each level, the resume line, missing and stale quote, VTI never paused, state kept between runs.

**Left out on purpose:** the Home summary sentence. The summary has a strict checker (`summary_check.py`), and a new sentence form would need a new pattern, a new check and a new streak reset. The status stays a separate Home card and does not touch the summary or the 14-day streak.

**Cost:** $0.

## 5. Order and size
1. **B first** (smaller, no refactor): one branch, one pull request.
2. **A second:** one branch, one pull request.
3. The two touch the same files (`build_dashboard.py`, `index.html`), so they go one after the other, not together.
4. Each is test-first, and checks must pass before merge.

## 6. Open questions for the reviewer
1. **Pause line:** 20% (rarely on), 10% (often on), or label only?
2. **Scope of a pause:** single stocks only (my suggestion), or everything except VTI?
3. **Sizer wording:** "room under your rules" (my suggestion, consistent with the app) or a plain "suggested amount"?
4. **Volatility weighting:** keep it, or simply cap by the ceilings and split the rest equally?
5. **Trading with fractional shares:** I assumed dollar amounts work. I haven't checked that your Roth IRA allows fractional shares.

## 7. What I haven't verified
- I haven't read the open-source project's scripts, only its SKILL.md files.
- The illustration used 104 weekly returns from Yahoo, and wasn't compared with any other source.
- No code, data file or workflow in TickRun has been changed.
