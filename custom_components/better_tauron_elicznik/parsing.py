"""Pure parsing/normalization helpers for eLicznik responses and HTML flows."""
from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date as date_type
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from .const import (
    MAX_CHART_ENTRIES,
    TRUSTED_HTTPS_HOSTS,
    MAX_METER_ID_LENGTH,
    MAX_METERS,
    MAX_READINGS,
    MAX_TARIFF_LENGTH,
    MAX_ZONE_NAMES,
)
from .exceptions import TauronSchemaError
from .models import Dataset, HourlyEntry, MeterInfo, NormalizedDay, Reading

# Linear, bounded patterns only: no nested quantifiers or DOTALL backtracking over HTML.
_METER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TARIFF_RE = re.compile(r"Tariff\s*:\s*['\"]([^'\"]{1,64})['\"]")
_MAX_TARIFF_SCAN_CHARS = 200_000

_MAINTENANCE_WORDS = (
    "przerwa techniczna",
    "prace konserwacyjne",
    "serwis niedostępny",
    "strona jest niedostępna",
    "service unavailable",
    "under maintenance",
)
_CONSENT_WORDS = (
    "regulamin",
    "terms of service",
    "terms and conditions",
    "accept terms",
    "consent",
    "polityka prywatności",
    "privacy policy",
    "rodo",
    "akceptuj",
    "zgoda",
)


def valid_meter_id(value: Any) -> str | None:
    """Return a bounded, safe meter id or None."""
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if not text or len(text) > MAX_METER_ID_LENGTH or not _METER_ID_RE.fullmatch(text):
        return None
    return text


def bounded_meter_name(value: Any, fallback: str = "") -> str:
    text = str(value).strip() if value is not None else ""
    if not text:
        text = fallback
    return text[:100]


class _LoginFormParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.kc_action: str | None = None
        self.first_action: str | None = None
        self.actions: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "form":
            return
        values = {key.lower(): (value or "") for key, value in attrs}
        action = values.get("action", "").strip()
        if not action:
            return
        self.actions.append(action)
        if values.get("id") == "kc-form-login":
            if self.kc_action is None:
                self.kc_action = action
        elif self.first_action is None:
            self.first_action = action


class _MeterOptionsParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meters: list[MeterInfo] = []
        self._seen: set[str] = set()
        self._in_option = False
        self._attrs: dict[str, str] = {}
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "option":
            return
        self._finish_option()
        self._attrs = {key.lower(): (value or "") for key, value in attrs}
        self._text = []
        self._in_option = True

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "option":
            self._finish_option()
            return
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "option":
            self._finish_option()

    def handle_data(self, data: str) -> None:
        if self._in_option:
            self._text.append(data)

    def close(self) -> None:
        super().close()
        self._finish_option()

    def _finish_option(self) -> None:
        if not self._in_option:
            return
        attrs = self._attrs
        text = "".join(self._text)
        self._in_option = False
        self._attrs = {}
        self._text = []
        meter_id = valid_meter_id(attrs.get("value"))
        if meter_id is None or meter_id in self._seen or len(self.meters) >= MAX_METERS:
            return
        meter_type = ""
        raw_data = attrs.get("data-data")
        if raw_data:
            try:
                decoded = json.loads(raw_data[:512])
            except (ValueError, TypeError, RecursionError):
                decoded = None
            if isinstance(decoded, dict):
                meter_type = str(decoded.get("type", ""))[:16]
        name = text.strip() or meter_id
        self._seen.add(meter_id)
        self.meters.append(MeterInfo(meter_id=meter_id, meter_name=name, meter_type=meter_type))


def looks_like_maintenance(status: int | None, text: str | None, url: str | None = None) -> bool:
    if status in (502, 503, 504):
        return True
    if url and "/redirect_pwl" in url:
        return True
    lower = (text or "")[:5000].lower()
    return any(word in lower for word in _MAINTENANCE_WORDS)


_LOGIN_MARKERS = ("kc-form-login", "login-pf", "kc-feedback-text")
_LOGIN_HOSTS = ("logowanie.tauron-dystrybucja.pl", "logowanie.tauron.pl")


def _is_login_action(action: str) -> bool:
    try:
        parsed = urlsplit(html.unescape(action).strip())
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    path = "/" + parsed.path.lstrip("/").lower()
    if host in _LOGIN_HOSTS or (host in TRUSTED_HTTPS_HOSTS and host.startswith("logowanie.")):
        return True
    return (
        ("/realms/" in path and ("/login" in path or "/protocol/" in path or "/auth" in path))
        or path.rstrip("/").endswith("/login")
        or "/login/" in path
    )


def looks_like_login_page(text: str | None) -> bool:
    """Detect a Keycloak/login page by markers or a login form action, not loose keywords."""
    if not text:
        return False
    sample = text[:100_000]
    lower = sample.lower()
    if any(marker in lower for marker in _LOGIN_MARKERS):
        return True
    if "<form" not in lower or "password" not in lower:
        return False
    parser = _LoginFormParser()
    try:
        parser.feed(sample)
        parser.close()
    except Exception:
        return False
    return any(_is_login_action(action) for action in parser.actions)


def looks_like_consent_page(text: str | None) -> bool:
    if not text:
        return False
    lower = text[:20000].lower()
    return "<html" in lower and any(word in lower for word in _CONSENT_WORDS) and "<form" in lower


def classify_response(
    status: int | None,
    content_type: str | None,
    text: str | None,
    url: str | None,
) -> str:
    """Machine-readable response signature used in health/diagnostics (never stores bodies)."""
    if looks_like_maintenance(status, text, url):
        return "maintenance_html"
    if looks_like_login_page(text):
        return "login_html"
    if looks_like_consent_page(text):
        return "consent_html"
    stripped = (text or "").lstrip()
    if stripped.startswith(("{", "[")):
        return "json"
    if not stripped:
        return "empty"
    if "html" in (content_type or "").lower() or stripped.lower().startswith("<!doctype") or stripped.startswith("<"):
        return "unexpected_html"
    return "text"


def parse_login_form_action(text: str) -> str | None:
    """Extract the Keycloak (#kc-form-login) form action with a linear HTML parser."""
    parser = _LoginFormParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        return None
    if parser.kc_action is not None:
        return parser.kc_action
    return parser.first_action


def parse_meters(text: str) -> list[MeterInfo]:
    """Parse meter options from the eLicznik page with a linear HTML parser."""
    parser = _MeterOptionsParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        return list(parser.meters)
    return parser.meters


def parse_tariff(text: str) -> str | None:
    """Extract the tariff shown by the meter selection response (bounded scan, linear regex)."""
    if not text:
        return None
    decoded = html.unescape(text[:_MAX_TARIFF_SCAN_CHARS])
    match = _TARIFF_RE.search(decoded)
    if match:
        return match.group(1).strip()[:MAX_TARIFF_LENGTH]
    return None


def _float_or_none(value: Any) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _has_data(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    return item.get("EC") is not None and item.get("Status") is not None


def _zone_from_chart_zones(chart_zones: dict[str, Any], index: int) -> str | None:
    for zone, flags in chart_zones.items():
        if isinstance(flags, (list, tuple)) and index < len(flags) and flags[index]:
            return str(zone)
    return None


def _synthesize_entries(payload: dict[str, Any], day_str: str | None) -> list[Any]:
    values = payload.get("values")
    if not isinstance(values, list) or not values:
        return []
    zones_name = payload.get("zonesName")
    zone_names = zones_name if isinstance(zones_name, dict) else {}
    chart_zones = payload.get("chartZones")
    chart = chart_zones if isinstance(chart_zones, dict) else {}
    default_zone = str(next(iter(zone_names))) if zone_names else "1"
    entries: list[dict[str, Any]] = []
    for index, value in enumerate(values[:MAX_CHART_ENTRIES]):
        zone = _zone_from_chart_zones({str(k): v for k, v in chart.items()}, index) or default_zone
        entries.append(
            {
                "EC": value,
                "Date": day_str or "",
                "Hour": index + 1,
                "Zone": zone,
                "Status": "0" if value is not None else None,
            }
        )
    return entries


def normalize_chart_payload(payload: Any, day_date: str | None = None) -> NormalizedDay:
    """Normalize a chart JSON answer (allData or values/chartZones) and filter null hours."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise TauronSchemaError("chart_schema")
    data = payload["data"]
    raw_names = data.get("zonesName")
    zone_names: dict[str, str] = {}
    if isinstance(raw_names, dict):
        for key, value in list(raw_names.items())[:MAX_ZONE_NAMES]:
            if value is not None:
                zone_names[str(key)[:32]] = str(value)[:64]

    all_data = data.get("allData")
    values = data.get("values")
    if not isinstance(all_data, list):
        all_data = []
    if len(all_data) > MAX_CHART_ENTRIES:
        all_data = all_data[:MAX_CHART_ENTRIES]
    if isinstance(values, list) and len(values) > MAX_CHART_ENTRIES:
        values = values[:MAX_CHART_ENTRIES]
    rebuild = not all_data or any(not isinstance(item, dict) or not _has_data(item) for item in all_data)
    raw_entries: list[Any]
    if rebuild and isinstance(values, list) and values:
        raw_entries = _synthesize_entries(data, day_date)
    elif all_data:
        raw_entries = all_data
    elif isinstance(values, list):
        raw_entries = _synthesize_entries(data, day_date)
    elif "allData" in data:
        raw_entries = []
    else:
        raise TauronSchemaError("chart_schema")

    default_zone = str(next(iter(zone_names)))[:32] if zone_names else "1"
    entries: list[HourlyEntry] = []
    complete = bool(raw_entries)
    for index, item in enumerate(raw_entries):
        if not isinstance(item, dict) or not _has_data(item):
            complete = False
            continue
        ec = _float_or_none(item.get("EC"))
        if ec is None:
            complete = False
            continue
        date = str(item.get("Date") or day_date or "")
        if len(date) != 10:
            complete = False
            continue
        try:
            date_type.fromisoformat(date)
        except ValueError:
            complete = False
            continue
        raw_hour = item.get("Hour")
        if raw_hour in (None, ""):
            hour = index + 1
        else:
            try:
                hour = int(raw_hour)
            except (TypeError, ValueError):
                complete = False
                continue
        if not 1 <= hour <= 24:
            complete = False
            continue
        zone_value = item.get("Zone")
        zone = str(zone_value)[:32] if zone_value is not None else default_zone
        entries.append(
            HourlyEntry(date=date, hour=hour, zone=zone, ec=ec, status=str(item.get("Status"))[:16])
        )
    return NormalizedDay(entries=entries, zone_names=zone_names, complete=complete)


def parse_reading_payload(payload: Any) -> Reading | None:
    """Parse /odczyty/api answer; returns the latest valid register reading."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise TauronSchemaError("reading_schema")
    readings = payload["data"]
    if len(readings) > MAX_READINGS:
        readings = readings[-MAX_READINGS:]
    for item in reversed(readings):
        if not isinstance(item, dict) or item.get("C") is None:
            continue
        value = _float_or_none(item.get("C"))
        if value is None:
            continue
        partials: dict[str, float] = {}
        for key in ("S1", "S2", "S3"):
            parsed = _float_or_none(item.get(key))
            if parsed is not None:
                partials[key] = parsed
        date_value = item.get("Date")
        return Reading(value=value, date=str(date_value) if date_value is not None else None, partials=partials)
    return None


def merge_zone_names(base: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    for key, value in new.items():
        if key not in base and value:
            base[key] = value
    return base


@dataclass(slots=True)
class BalancedSummary:
    balance: float
    sum_consumption: float
    sum_generation: float
    zones: dict[str, float]
    data_range: str
    paired_hours: int
    unpaired_hours: int


def _common_entries(consumption: Dataset, generation: Dataset) -> tuple[list[HourlyEntry], list[HourlyEntry], int]:
    c_by_key = consumption.entries_by_key()
    g_by_key = generation.entries_by_key()
    keys = sorted(set(c_by_key) & set(g_by_key))
    unpaired = len(set(c_by_key) ^ set(g_by_key))
    return [c_by_key[key] for key in keys], [g_by_key[key] for key in keys], unpaired


def balanced_summary(consumption: Dataset, generation: Dataset) -> BalancedSummary:
    """Compute the balanced sensor summary on hours present in both datasets only."""
    c_entries, g_entries, unpaired = _common_entries(consumption, generation)
    zone_names = merge_zone_names(dict(consumption.zone_names), generation.zone_names)
    zones: dict[str, float] = {}
    sum_consumption = 0.0
    sum_generation = 0.0
    for c_entry, g_entry in zip(c_entries, g_entries, strict=True):
        balance = c_entry.ec - g_entry.ec
        zone_id = c_entry.zone or g_entry.zone
        zone = zone_names.get(zone_id) or f"zone_{zone_id}"
        if balance > 0:
            sum_consumption += balance
            key = f"{zone}_consumption"
        else:
            sum_generation += balance
            key = f"{zone}_generation"
        zones[key] = round(zones.get(key, 0.0) + balance, 3)
    data_range = f"{c_entries[0].date} - {c_entries[-1].date}" if c_entries else ""
    return BalancedSummary(
        balance=round(sum_consumption + sum_generation, 3),
        sum_consumption=round(sum_consumption, 3),
        sum_generation=round(sum_generation, 3),
        zones=zones,
        data_range=data_range,
        paired_hours=len(c_entries),
        unpaired_hours=unpaired,
    )


def balanced_datasets(consumption: Dataset, generation: Dataset) -> tuple[Dataset, Dataset, int]:
    """Build balanced hourly series for external statistics (generation positive magnitude)."""
    c_entries, g_entries, unpaired = _common_entries(consumption, generation)
    zone_names = merge_zone_names(dict(consumption.zone_names), generation.zone_names)
    balanced_c: list[HourlyEntry] = []
    balanced_g: list[HourlyEntry] = []
    for c_entry, g_entry in zip(c_entries, g_entries, strict=True):
        balance = c_entry.ec - g_entry.ec
        balanced_c.append(
            HourlyEntry(
                date=c_entry.date,
                hour=c_entry.hour,
                zone=c_entry.zone,
                ec=round(balance, 6) if balance > 0 else 0.0,
            )
        )
        balanced_g.append(
            HourlyEntry(
                date=g_entry.date,
                hour=g_entry.hour,
                zone=g_entry.zone,
                ec=round(-balance, 6) if balance < 0 else 0.0,
            )
        )
    return (
        Dataset(entries=balanced_c, zone_names=zone_names),
        Dataset(entries=balanced_g, zone_names=zone_names),
        unpaired,
    )


def dataset_from_normalized(normalized: NormalizedDay | None) -> Dataset | None:
    if normalized is None or not normalized.entries:
        return None
    return normalized.dataset()


@dataclass(slots=True)
class YamlBlock:
    key: str
    config: dict[str, Any]
    file: str
    line: str
    platform: str = "tauron_amiplus"
    extra: dict[str, Any] = field(default_factory=dict)
