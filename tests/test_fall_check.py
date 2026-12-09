"""A stock that fell hard must have the fall explained by a real headline."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from bear_check import HEADLINES_MARKER
from fall_check import FALL_THRESHOLD_PCT, fall_rule, verified_fall_reason

SOURCE = (f"- Revenue: $3B\n{HEADLINES_MARKER} — 2026-11-06]\n"
          "- [2026-10-30] Reddit stock plunges 29% after weak outlook (CNBC)\n\nRULES: be careful")


def _note(reason, evidence):
    return f"WHY_IT_FELL: {reason}\nFALL_EVIDENCE: {evidence}\nVERDICT: PASS"


def test_rule_only_for_big_falls():
    assert fall_rule(FALL_THRESHOLD_PCT - 1)
    assert fall_rule(-5) == ""
    assert fall_rule(None) == ""


def test_reason_backed_by_a_headline_is_kept():
    note = _note("Weak outlook.", "Reddit stock plunges 29% after weak outlook")
    assert verified_fall_reason(note, SOURCE) == "Weak outlook."


def test_evidence_match_ignores_case_and_quotes():
    note = _note("Weak outlook.", '"reddit STOCK plunges 29% after weak outlook"')
    assert verified_fall_reason(note, SOURCE) == "Weak outlook."


def test_invented_evidence_is_rejected():
    note = _note("Fraud.", "Reddit accused of fraud by regulators")
    assert verified_fall_reason(note, SOURCE) is None


def test_evidence_from_the_data_section_is_not_a_headline():
    assert verified_fall_reason(_note("Revenue.", "- Revenue: $3B"), SOURCE) is None


def test_evidence_from_the_rules_after_the_headlines_is_rejected():
    assert verified_fall_reason(_note("x", "RULES: be careful"), SOURCE) is None


def test_headline_about_a_rise_cannot_explain_a_fall():
    source = f"{HEADLINES_MARKER}]\n- Vistra Shares Rise 5% Despite Revenue Miss (Yahoo)\n"
    note = _note("Market rotation.", "Vistra Shares Rise 5% Despite Revenue Miss")
    assert verified_fall_reason(note, source) is None


def test_neutral_headline_cannot_explain_a_fall():
    source = f"{HEADLINES_MARKER}]\n- Vistra names a new chief financial officer (Yahoo)\n"
    assert verified_fall_reason(_note("x", "Vistra names a new chief financial officer"), source) is None


def test_missing_lines_mean_unexplained():
    assert verified_fall_reason("VERDICT: PASS", SOURCE) is None


def test_unknown_reason_is_unexplained():
    assert verified_fall_reason(_note("unknown", "none"), SOURCE) is None


# NVDA, 2026-12-08: 46% below its high, a note with a real reason and a real quote, and the
# reason was dropped because "delays" and "investigates" were not on the list of falling words.
NVDA_HEADLINE = "Nvidia delays 10-Q report, investigates ex-sales chief for relationship with customer"


def _nvda(headline):
    return f"{HEADLINES_MARKER}]\n- {headline} (CNBC)\n"


def test_bad_news_that_is_not_a_price_move_can_explain_a_fall():
    note = _note("A delayed filing and an investigation.", NVDA_HEADLINE)
    assert verified_fall_reason(note, _nvda(NVDA_HEADLINE)) == "A delayed filing and an investigation."


def test_other_bad_news_wording_is_accepted():
    for headline in ("Piper Sandler Downgrades General Mills to Neutral From Overweight",
                     "Microsoft Faces Consumer Probes Over Microsoft 365 And Copilot Changes",
                     "Adobe Second-Quarter Results Top Estimates; CFO Resigns"):
        assert verified_fall_reason(_note("x", headline), _nvda(headline)) == "x"


def test_mixed_headline_cannot_explain_a_fall():
    for headline in ("Shrugs off delay as shares rise", "Datadog upgraded, Accenture downgraded: top analyst calls"):
        assert verified_fall_reason(_note("x", headline), _nvda(headline)) is None


def test_law_firm_notices_do_not_count():
    headline = "SueWallSt Reminds Shareholders of a Lead Plaintiff Deadline in AppLovin Corporation"
    assert verified_fall_reason(_note("x", headline), _nvda(headline)) is None
