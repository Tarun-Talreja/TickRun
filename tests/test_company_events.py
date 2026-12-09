"""NVIDIA's 2026-12-04 late-filing notice said its auditor's and its own internal-control
conclusions "should no longer be relied upon". It was not an 8-K, so the app showed no serious news."""
from datetime import date

from company_events import NON_RELIANCE_RE, filing_events, with_non_reliance

TODAY = date(2026, 12, 9)


def recent(*rows):
    return {"form": [r[0] for r in rows], "filingDate": [r[1] for r in rows], "items": [r[2] for r in rows],
            "accessionNumber": [r[3] for r in rows], "primaryDocument": [r[4] for r in rows]}


NT = ("NT 10-Q", "2026-12-04", "", "0001045810-26-000095", "q3fy27nt10-q.htm")


def test_late_quarterly_report_is_serious_news_with_a_link():
    [event] = filing_events(recent(NT), TODAY, cik="0001045810")
    assert event["text"] == "The company said it can't file its quarterly report on time"
    assert event["date"] == "2026-12-04" and event["source"] == "SEC filing"
    assert event["url"] == "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000095/q3fy27nt10-q.htm"


def test_late_annual_report_too():
    [event] = filing_events(recent(("NT 10-K", "2026-12-04", "", "0001-26-1", "a.htm")), TODAY, cik="1")
    assert "annual report" in event["text"]


def test_ordinary_filings_are_not_events():
    rows = recent(("10-Q", "2026-12-04", "", "a", "a.htm"), ("8-K", "2026-12-04", "2.02,9.01", "b", "b.htm"))
    assert filing_events(rows, TODAY, cik="1") == []


def test_old_late_notice_ages_out():
    old = ("NT 10-Q", "2026-05-01", "", "x", "x.htm")
    assert filing_events(recent(old), TODAY, cik="1") == []


def test_8k_item_events_still_work():
    rows = recent(("8-K", "2026-12-01", "4.02", "c", "c.htm"))
    assert filing_events(rows, TODAY, cik="1")[0]["text"] == "The company said past financial statements can't be relied on"


def test_non_reliance_wording_is_added_to_a_late_notice():
    text = "The conclusions ... should no longer be relied upon. NVIDIA has discussed ..."
    [event] = with_non_reliance(filing_events(recent(NT), TODAY, cik="1"), lambda url: text)
    assert event["text"].endswith("and that earlier financial or internal-control conclusions can't be relied on")


def test_a_plain_late_notice_stays_plain():
    [event] = with_non_reliance(filing_events(recent(NT), TODAY, cik="1"), lambda url: "We need more time.")
    assert event["text"] == "The company said it can't file its quarterly report on time"


def test_an_unreadable_notice_keeps_the_late_filing_event():
    def broken(url):
        raise ValueError("no network")

    [event] = with_non_reliance(filing_events(recent(NT), TODAY, cik="1"), broken)
    assert "can't file its quarterly report" in event["text"]


def test_wording_match_ignores_case_and_line_breaks():
    assert NON_RELIANCE_RE.search("SHOULD NO LONGER\n BE RELIED   UPON")
