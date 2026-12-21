"""Typed data models shared by the eLicznik client, coordinator, sensors and statistics."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date as date_type, datetime
from enum import StrEnum
from typing import Any

from .const import MAX_DATASET_ENTRIES, MAX_ZONE_NAMES


def valid_iso_date(value: Any) -> bool:
    """Return True only for canonical YYYY-MM-DD dates (rejecting ISO week dates)."""
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        parsed = date_type.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def parse_hour_value(value: Any) -> int | None:
    """Parse an hour in 1..24, rejecting bools, fractional floats and junk."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        hour = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        hour = int(value)
    elif isinstance(value, str):
        try:
            hour = int(value)
        except ValueError:
            return None
    else:
        return None
    return hour if 1 <= hour <= 24 else None


class DataKind(StrEnum):
    CONSUMPTION = "consumption"
    GENERATION = "generation"


@dataclass(frozen=True, slots=True)
class MeterInfo:
    meter_id: str
    meter_name: str
    meter_type: str


@dataclass(frozen=True, slots=True)
class HourlyEntry:
    date: str
    hour: int
    zone: str
    ec: float
    status: str | None = None

    @property
    def key(self) -> tuple[str, int]:
        return (self.date, self.hour)


@dataclass(slots=True)
class Dataset:
    entries: list[HourlyEntry] = field(default_factory=list)
    zone_names: dict[str, str] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.entries)

    @property
    def date_range(self) -> str | None:
        if not self.entries:
            return None
        dates = [entry.date for entry in self.entries]
        return f"{min(dates)} - {max(dates)}"

    @property
    def total(self) -> float:
        return round(sum(entry.ec for entry in self.entries), 3)

    def zone_name(self, zone: str) -> str:
        return self.zone_names.get(zone) or f"zone_{zone}"

    def zone_totals(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for entry in self.entries:
            name = self.zone_name(entry.zone)
            totals[name] = round(totals.get(name, 0.0) + entry.ec, 3)
        return totals

    def entries_by_key(self) -> dict[tuple[str, int], HourlyEntry]:
        return {entry.key: entry for entry in self.entries}

    def to_cache(self) -> dict[str, Any]:
        return {
            "entries": [
                [entry.date, entry.hour, entry.zone, entry.ec] for entry in self.entries
            ],
            "zone_names": dict(self.zone_names),
        }

    @classmethod
    def from_cache(cls, data: Any) -> Dataset | None:
        if not isinstance(data, dict):
            return None
        raw_entries = data.get("entries")
        raw_names = data.get("zone_names", {})
        if not isinstance(raw_entries, list) or not isinstance(raw_names, dict):
            return None
        if len(raw_entries) > MAX_DATASET_ENTRIES or len(raw_names) > MAX_ZONE_NAMES:
            return None
        entries: list[HourlyEntry] = []
        try:
            for item in raw_entries:
                if not isinstance(item, list) or len(item) != 4:
                    return None
                date, hour, zone, ec = item
                date_value = str(date)
                hour_value = parse_hour_value(hour)
                ec_value = float(ec)
                if (
                    not valid_iso_date(date_value)
                    or hour_value is None
                    or not math.isfinite(ec_value)
                ):
                    return None
                entries.append(
                    HourlyEntry(date_value, hour_value, str(zone)[:32], ec_value)
                )
            zone_names = {
                str(k)[:32]: str(v)[:64]
                for k, v in list(raw_names.items())[:MAX_ZONE_NAMES]
                if v is not None
            }
        except (TypeError, ValueError, OverflowError):
            return None
        return cls(entries=entries, zone_names=zone_names)


@dataclass(slots=True)
class NormalizedDay:
    entries: list[HourlyEntry]
    zone_names: dict[str, str]
    complete: bool

    def dataset(self) -> Dataset:
        return Dataset(entries=list(self.entries), zone_names=dict(self.zone_names))


@dataclass(frozen=True, slots=True)
class Reading:
    value: float
    date: str | None = None
    partials: dict[str, float] = field(default_factory=dict)

    def attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {}
        if self.date is not None:
            attrs["date"] = self.date
        attrs.update(self.partials)
        return attrs


@dataclass(slots=True)
class DataSetBundle:
    reading: Reading | None = None
    daily: Dataset | None = None
    daily_date: str | None = None
    monthly: Dataset | None = None
    yearly: Dataset | None = None
    month_hourly: Dataset | None = None
    last_30_days_hourly: Dataset | None = None
    last_12_months_hourly: Dataset | None = None
    year_hourly: Dataset | None = None
    configurable_hourly: Dataset | None = None


@dataclass(slots=True)
class RawData:
    tariff: str
    consumption: DataSetBundle
    generation: DataSetBundle
    fetched_at: datetime
    partial_errors: dict[str, str] = field(default_factory=dict)

    def balance_daily(self) -> tuple[Dataset, Dataset] | None:
        return self._balance(self.consumption.daily, self.generation.daily)

    def balance_monthly(self) -> tuple[Dataset, Dataset] | None:
        return self._balance(self.consumption.monthly, self.generation.monthly)

    def balance_yearly(self) -> tuple[Dataset, Dataset] | None:
        return self._balance(self.consumption.yearly, self.generation.yearly)

    def balance_last_12_months_hourly(self) -> tuple[Dataset, Dataset] | None:
        return self._balance(self.consumption.last_12_months_hourly, self.generation.last_12_months_hourly)

    def balance_configurable_hourly(self) -> tuple[Dataset, Dataset] | None:
        return self._balance(self.consumption.configurable_hourly, self.generation.configurable_hourly)

    @staticmethod
    def _balance(consumption: Dataset | None, generation: Dataset | None) -> tuple[Dataset, Dataset] | None:
        if not consumption or not generation:
            return None
        return consumption, generation


@dataclass(slots=True)
class EndpointRecord:
    status: int | None = None
    content_type: str | None = None
    signature: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "content_type": (self.content_type or "").split(";")[0].strip() or None,
            "signature": self.signature,
        }


@dataclass(slots=True)
class HealthState:
    last_error_reason: str | None = None
    last_error_status: int | None = None
    last_error_signature: str | None = None
    last_success_at: datetime | None = None
    last_attempt_at: datetime | None = None
    consecutive_failures: int = 0
    partial_errors: dict[str, str] = field(default_factory=dict)
    unpaired_hours: int = 0
    rate_limit_until: datetime | None = None
    statistics_last_error: str | None = None
    statistics_last_success_at: datetime | None = None
    endpoints: dict[str, EndpointRecord] = field(default_factory=dict)

    def record_endpoint(self, name: str, status: int | None, content_type: str | None, signature: str | None) -> None:
        self.endpoints[name] = EndpointRecord(status=status, content_type=content_type, signature=signature)
