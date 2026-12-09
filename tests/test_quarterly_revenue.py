"""Yahoo stopped sending "Total Revenue" in early Dec 2026. Margins then fell back to
Yahoo's own operatingMargins for every stock (META 37.8% against 20.1% reported)."""
from types import SimpleNamespace

import pandas as pd

from refresh_quotes import _latest_op_margin, _latest_quarter

NEW, OLD = pd.Timestamp("2026-09-30"), pd.Timestamp("2026-06-30")


def ticker(rows: dict) -> SimpleNamespace:
    return SimpleNamespace(quarterly_income_stmt=pd.DataFrame.from_dict(rows, orient="index", columns=[NEW, OLD]))


WITHOUT_TOTAL = ticker({"Operating Income": [20.0, 30.0], "Gross Profit": [60.0, 55.0],
                        "Cost Of Revenue": [40.0, 35.0], "Operating Revenue": [127.0, 110.0]})


def test_margin_uses_gross_profit_plus_cost_when_total_revenue_is_missing():
    assert _latest_op_margin(WITHOUT_TOTAL, {"operatingMargins": 0.378}) == 20.0


def test_latest_quarter_survives_a_missing_total_revenue_row():
    assert _latest_quarter(WITHOUT_TOTAL, 1.0) == {"latest_quarter_end": "2026-09-30",
                                                   "latest_quarter_revenue": 100.0}


def test_total_revenue_wins_when_present():
    t = ticker({"Operating Income": [20.0, 30.0], "Total Revenue": [80.0, 90.0],
                "Gross Profit": [60.0, 55.0], "Cost Of Revenue": [40.0, 35.0]})
    assert _latest_op_margin(t, {}) == 25.0


def test_no_revenue_at_all_falls_back_to_yahoo():
    t = ticker({"Operating Income": [20.0, 30.0], "Operating Revenue": [127.0, 110.0]})
    assert _latest_op_margin(t, {"operatingMargins": 0.15}) == 15.0
    assert _latest_quarter(t, 1.0)["latest_quarter_end"] is None
