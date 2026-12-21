"""Date helpers for eLicznik ranges and cache retention (Europe/Warsaw calendar)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .const import (
    API_DATE_FORMAT,
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    MAX_RANGE_DAYS,
)

WARSAW = ZoneInfo("Europe/Warsaw")


def today_warsaw(now: datetime) -> date:
    """Return the calendar date in TAURON's timezone."""
    if now.tzinfo is None:
        return now.replace(tzinfo=WARSAW).date()
    return now.astimezone(WARSAW).date()


def one_year_before(value: date | datetime) -> date | datetime:
    """Same date one year earlier; 29 February becomes 28 February."""
    try:
        return value.replace(year=value.year - 1)
    except ValueError:
        return value.replace(year=value.year - 1, day=28)


def parse_date(value: Any) -> date | None:
    """Parse a config/option date (date object, ISO date or legacy PL format)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in (API_DATE_FORMAT, "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def format_api_date(value: date) -> str:
    return value.strftime(API_DATE_FORMAT)


def format_date(value: datetime) -> str:
    return format_api_date(today_warsaw(value))


def day_range(start: date, end: date) -> list[date]:
    """Inclusive list of calendar days; empty when end is before start."""
    if end < start:
        return []
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def cache_cutoff(options: dict[str, Any], today: date) -> date:
    """Oldest cached day to keep for the configured options (fixes configurable range cutoff)."""
    cutoff = today - timedelta(days=32)
    if options.get(CONF_SHOW_12_MONTHS):
        cutoff = min(cutoff, one_year_before(today) - timedelta(days=2))
    if options.get(CONF_SHOW_BALANCED_YEAR):
        cutoff = min(cutoff, date(today.year, 1, 1) - timedelta(days=2))
    if options.get(CONF_SHOW_CONFIGURABLE):
        configurable = parse_date(options.get(CONF_SHOW_CONFIGURABLE_DATE))
        if configurable is not None:
            oldest = today - timedelta(days=MAX_RANGE_DAYS)
            bounded = max(configurable, oldest)
            cutoff = min(cutoff, bounded - timedelta(days=2))
    return cutoff


def day_from_offset(today: date, days_before: int) -> date:
    return today - timedelta(days=days_before)
