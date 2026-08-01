"""Date parsing tests."""

from __future__ import annotations

from datetime import date

from audition_watcher.dates import is_confidently_expired, parse_date_text


def test_parse_full_month_day_year() -> None:
    parsed = parse_date_text("August 12, 2026")
    assert parsed.value == date(2026, 8, 12)
    assert parsed.confidence >= 0.9


def test_parse_abbreviated_month() -> None:
    parsed = parse_date_text("Aug. 12", scan_date=date(2026, 8, 1))
    assert parsed.value == date(2026, 8, 12)


def test_parse_numeric() -> None:
    parsed = parse_date_text("8/12/26")
    assert parsed.value == date(2026, 8, 12)


def test_parse_due_friday() -> None:
    # 2026-08-01 is a Saturday; next Friday is 2026-08-07
    parsed = parse_date_text("Submissions due Friday", scan_date=date(2026, 8, 1))
    assert parsed.value == date(2026, 8, 7)


def test_parse_through_date() -> None:
    parsed = parse_date_text("Accepting submissions through August 20", scan_date=date(2026, 8, 1))
    assert parsed.value == date(2026, 8, 20)


def test_uncertain_date_not_expired() -> None:
    parsed = parse_date_text("sometime soon")
    assert parsed.value is None
    assert not is_confidently_expired(parsed)


def test_confident_past_date_expired() -> None:
    parsed = parse_date_text("January 1, 2020")
    assert is_confidently_expired(parsed, as_of=date(2026, 8, 1))
