"""Robust audition date parsing."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta

from audition_watcher.schemas import ParsedDate

MONTHS = {
    "january": 1,
    "jan": 1,
    "jan.": 1,
    "february": 2,
    "feb": 2,
    "feb.": 2,
    "march": 3,
    "mar": 3,
    "mar.": 3,
    "april": 4,
    "apr": 4,
    "apr.": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "jun.": 6,
    "july": 7,
    "jul": 7,
    "jul.": 7,
    "august": 8,
    "aug": 8,
    "aug.": 8,
    "september": 9,
    "sep": 9,
    "sep.": 9,
    "sept": 9,
    "sept.": 9,
    "october": 10,
    "oct": 10,
    "oct.": 10,
    "november": 11,
    "nov": 11,
    "nov.": 11,
    "december": 12,
    "dec": 12,
    "dec.": 12,
}

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _infer_year(month: int, day: int, scan_date: date) -> int:
    candidate = date(scan_date.year, month, day)
    # If the date is more than ~45 days in the past, assume next year.
    if candidate < scan_date - timedelta(days=45):
        return scan_date.year + 1
    return scan_date.year


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date_text(text: str, scan_date: date | None = None) -> ParsedDate:
    """Parse common audition date formats. Never marks expired when uncertain."""
    original = text.strip()
    if not original:
        return ParsedDate(original_text=text, value=None, confidence=0.0)

    today = scan_date or date.today()
    lowered = original.lower()

    # Relative weekday: "Submissions due Friday"
    weekday_match = re.search(
        r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        lowered,
    )
    if weekday_match and not re.search(r"\d", lowered):
        target = WEEKDAYS[weekday_match.group(1)]
        days_ahead = (target - today.weekday()) % 7
        if days_ahead == 0 and "due" in lowered:
            days_ahead = 7
        value = today + timedelta(days=days_ahead)
        return ParsedDate(
            original_text=original,
            value=value,
            confidence=0.7,
            expired=value < today,
        )

    # Month Day, Year / Aug. 12 / August 12, 2026
    month_day = re.search(
        r"\b("
        + "|".join(re.escape(m) for m in MONTHS)
        + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*((?:19|20)\d{2}))?\b",
        lowered,
    )
    if month_day:
        month = MONTHS[month_day.group(1).rstrip(".")]
        day = int(month_day.group(2))
        year_text = month_day.group(3)
        year = int(year_text) if year_text else _infer_year(month, day, today)
        value = _safe_date(year, month, day)
        confidence = 0.95 if year_text else 0.75
        # Range: August 12 - August 20, 2026
        range_match = re.search(
            r"\b("
            + "|".join(re.escape(m) for m in MONTHS)
            + r")\.?\s+(\d{1,2}).{0,20}?\b("
            + "|".join(re.escape(m) for m in MONTHS)
            + r")\.?\s+(\d{1,2})(?:,?\s*((?:19|20)\d{2}))?\b",
            lowered,
        )
        end_value = None
        if range_match:
            end_month = MONTHS[range_match.group(3).rstrip(".")]
            end_day = int(range_match.group(4))
            end_year = int(range_match.group(5)) if range_match.group(5) else year
            end_value = _safe_date(end_year, end_month, end_day)
        return ParsedDate(
            original_text=original,
            value=value,
            end_value=end_value,
            confidence=confidence,
            expired=(value < today) if value and confidence >= 0.75 else None,
        )

    # Numeric: 8/12/26 or 08/12/2026
    numeric = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", lowered)
    if numeric:
        month, day, year_raw = (int(numeric.group(1)), int(numeric.group(2)), int(numeric.group(3)))
        year = year_raw if year_raw >= 100 else 2000 + year_raw
        value = _safe_date(year, month, day)
        return ParsedDate(
            original_text=original,
            value=value,
            confidence=0.9 if value else 0.0,
            expired=(value < today) if value else None,
        )

    # ISO-ish
    iso = re.search(r"\b((?:19|20)\d{2})-(\d{1,2})-(\d{1,2})\b", lowered)
    if iso:
        value = _safe_date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        return ParsedDate(
            original_text=original,
            value=value,
            confidence=0.95 if value else 0.0,
            expired=(value < today) if value else None,
        )

    # "through August 20"
    through = re.search(
        r"(?:through|until|by)\s+("
        + "|".join(re.escape(m) for m in MONTHS)
        + r")\.?\s+(\d{1,2})(?:,?\s*((?:19|20)\d{2}))?",
        lowered,
    )
    if through:
        month = MONTHS[through.group(1).rstrip(".")]
        day = int(through.group(2))
        year = int(through.group(3)) if through.group(3) else _infer_year(month, day, today)
        value = _safe_date(year, month, day)
        return ParsedDate(
            original_text=original,
            value=value,
            confidence=0.8 if value else 0.0,
            expired=(value < today) if value else None,
        )

    return ParsedDate(original_text=original, value=None, confidence=0.0)


def is_confidently_expired(parsed: ParsedDate | None, as_of: date | None = None) -> bool:
    if parsed is None or parsed.value is None:
        return False
    if parsed.confidence < 0.7:
        return False
    today = as_of or date.today()
    compare = parsed.end_value or parsed.value
    return compare < today


def format_month_day(d: date) -> str:
    return f"{calendar.month_name[d.month]} {d.day}, {d.year}"


def parse_datetime_flag(value: str) -> datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    return datetime.fromisoformat(cleaned)
