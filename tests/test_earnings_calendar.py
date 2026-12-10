"""2026-12-09: Yahoo dated AVGO's report 4:00pm ET, the list dropped it at 4:03pm, and the summary
check (which goes by New York date) withheld the Home summary: AVGO reports after the bell."""
from datetime import datetime, timedelta, timezone

from earnings_calendar import LOOKAHEAD_DAYS, is_upcoming

UTC = timezone.utc


def test_a_report_stays_listed_through_its_day_even_after_its_listed_time():
    report = datetime(2026, 12, 9, 21, 0, tzinfo=UTC)      # 4:00pm ET
    assert is_upcoming(report, datetime(2026, 12, 9, 21, 3, tzinfo=UTC))
    assert is_upcoming(report, datetime(2026, 12, 10, 0, 58, tzinfo=UTC))     # 7:58pm ET, still Dec 9


def test_it_drops_once_the_new_york_day_is_over():
    report = datetime(2026, 12, 9, 21, 0, tzinfo=UTC)
    assert not is_upcoming(report, datetime(2026, 12, 10, 5, 1, tzinfo=UTC))  # 12:01am ET Dec 10


def test_a_later_report_is_listed():
    now = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    assert is_upcoming(now + timedelta(days=8), now)


def test_a_report_beyond_the_lookahead_is_not():
    now = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    assert not is_upcoming(now + timedelta(days=LOOKAHEAD_DAYS + 1), now)


def test_a_report_late_on_new_years_eve_new_york_time_counts_for_that_day():
    report = datetime(2027, 1, 1, 3, 0, tzinfo=UTC)         # 10pm ET Dec 31
    assert is_upcoming(report, datetime(2026, 12, 31, 20, 0, tzinfo=UTC))
