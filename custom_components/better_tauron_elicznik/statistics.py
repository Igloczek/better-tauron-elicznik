"""External long-term statistics for Better Tauron eLicznik (upstream IDs preserved)."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any, cast
from zoneinfo import ZoneInfo

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics, get_last_statistics
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import as_utc

from .const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_SHOW_BALANCED,
    CONF_SHOW_GENERATION,
    DATA_YAML_BLOCKS,
    DOMAIN,
    ORIGINAL_DOMAIN,
    STATISTIC_NAME_PREFIX,
    STATISTICS_DOMAIN,
    TYPE_BALANCED_DAILY,
    TYPE_BALANCED_LAST_12_MONTHS,
    TYPE_BALANCED_MONTHLY,
    TYPE_BALANCED_YEARLY,
)
from .dates import today_warsaw
from .models import DataKind, Dataset, HealthState, HourlyEntry, RawData
from .parsing import balanced_datasets

_LOGGER = logging.getLogger(__name__)
WARSAW = ZoneInfo("Europe/Warsaw")
_HISTORY_START = datetime(2010, 1, 1, tzinfo=timezone.utc)


def _to_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StatisticsUpdater:
    def __init__(
        self,
        hass: HomeAssistant,
        client: Any,
        entry: Any,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.hass = hass
        self.client = client
        self.entry = entry
        self._now = now or _utcnow
        self.meter_id: str = str(entry.data.get(CONF_METER_ID) or "")
        self.meter_name: str = str(entry.data.get(CONF_METER_NAME) or entry.title)
        self.show_generation = bool(entry.options.get(CONF_SHOW_GENERATION, False))
        self.show_balanced = bool(entry.options.get(CONF_SHOW_BALANCED, False))
        self.health: HealthState | None = getattr(client, "health", None)

    @staticmethod
    def statistics_conflict(hass: HomeAssistant, entry: Any) -> str | None:
        """Whether another active integration/platform writes the same meter statistics."""
        meter_id = entry.data.get(CONF_METER_ID)
        if not meter_id:
            return None
        for other in hass.config_entries.async_entries(DOMAIN):
            if (
                other.entry_id != entry.entry_id
                and other.data.get(CONF_METER_ID) == meter_id
                and other.disabled_by is None
            ):
                return "another_entry"
        for original in hass.config_entries.async_entries(ORIGINAL_DOMAIN):
            if original.data.get(CONF_METER_ID) == meter_id and original.disabled_by is None:
                return "original_entry"
        blocks = hass.data.get(DATA_YAML_BLOCKS)
        if isinstance(blocks, list):
            for block in blocks:
                config = getattr(block, "config", None)
                if isinstance(config, dict) and config.get(CONF_METER_ID) == meter_id:
                    return "yaml_platform"
        registry = er.async_get(hass)
        prefix = f"tauron-yaml-{meter_id}-"
        for reg_entry in registry.entities.values():
            if (
                reg_entry.platform == ORIGINAL_DOMAIN
                and reg_entry.unique_id.startswith(prefix)
                and hass.states.get(reg_entry.entity_id) is not None
            ):
                return "yaml_platform"
        return None

    def get_stats_id(self, suffix: str) -> str:
        return f"{STATISTICS_DOMAIN}:{self.meter_id}_{suffix}".lower()

    def get_stats_name(self, suffix: str) -> str:
        return f"{STATISTIC_NAME_PREFIX} {self.meter_name} {suffix}"

    def are_stats_up_to_date(self, last_stats_end: datetime | None) -> bool:
        if last_stats_end is None:
            return False
        now = self._now()
        return (as_utc(now) - as_utc(last_stats_end)).days < 30

    @staticmethod
    def _zone_map(dataset: Dataset) -> dict[str, str]:
        zones: dict[str, str] = {}
        for entry in dataset.entries:
            if entry.zone not in zones:
                zones[entry.zone] = dataset.zone_names.get(entry.zone) or f"zone_{entry.zone}"
        for zone_id, name in dataset.zone_names.items():
            zones.setdefault(zone_id, name or f"zone_{zone_id}")
        return zones

    async def prepare_stats_ids(self, zones: dict[str, str]) -> dict[str, dict[str, Any]]:
        suffixes: list[dict[str, Any]] = [
            {"id": "consumption", "name": "consumption", "data": "consumption", "zone": None}
        ]
        if self.show_generation:
            suffixes.append(
                {"id": "generation", "name": "generation", "data": "generation", "zone": None}
            )
        if self.show_balanced:
            suffixes.append(
                {
                    "id": "balanced_consumption",
                    "name": "balanced consumption",
                    "data": "balanced_consumption",
                    "zone": None,
                }
            )
            suffixes.append(
                {
                    "id": "balanced_generation",
                    "name": "balanced generation",
                    "data": "balanced_generation",
                    "zone": None,
                }
            )
        if len(zones) > 1:
            base = list(suffixes)
            for suffix in base:
                for zone_id, zone_name in zones.items():
                    suffixes.append(
                        {
                            "id": f"{suffix['id']}_zone_{zone_id}",
                            "name": f"{suffix['name']} {zone_name}",
                            "data": suffix["data"],
                            "zone": zone_id,
                        }
                    )
        all_stat_ids: dict[str, dict[str, Any]] = {
            self.get_stats_id(suffix["id"]): {
                "name": self.get_stats_name(suffix["name"]),
                "zone": suffix["zone"],
                "data_source": suffix["data"],
                "last_stats_end": None,
            }
            for suffix in suffixes
        }
        for stat_id, info in all_stat_ids.items():
            info["last_stats_end"] = await self.get_last_stats_date(stat_id)
        return all_stat_ids

    async def get_last_stats(self, statistic_id: str) -> dict[str, Any]:
        return await get_instance(self.hass).async_add_executor_job(
            get_last_statistics,
            self.hass,
            1,
            statistic_id,
            True,
            {"state", "sum"},
        )

    async def _latest_record(self, statistic_id: str) -> dict[str, Any] | None:
        try:
            last_stats = await self.get_last_stats(statistic_id)
        except Exception:
            return None
        if not isinstance(last_stats, dict):
            return None
        records = last_stats.get(statistic_id)
        if isinstance(records, list) and records and isinstance(records[0], dict):
            return records[0]
        return None

    async def _previous_record(
        self, statistic_id: str, first_entry: HourlyEntry
    ) -> dict[str, Any] | None:
        """Return the newest statistics row strictly before the first entry's start."""
        from homeassistant.components.recorder.statistics import statistics_during_period

        try:
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period,
                self.hass,
                _HISTORY_START,
                self.get_time(first_entry),
                [statistic_id],
                "hour",
                None,
                {"state", "sum"},
            )
        except Exception:
            raise HomeAssistantError("statistics_query_failed") from None
        if not isinstance(stats, dict):
            raise HomeAssistantError("statistics_query_failed")
        records = stats.get(statistic_id)
        if records is None:
            return None
        if not isinstance(records, list):
            raise HomeAssistantError("statistics_query_failed")
        for record in reversed(records):
            if isinstance(record, dict) and record.get("start") is not None:
                return cast(dict[str, Any], record)
        return None

    async def get_last_stats_date(self, statistic_id: str) -> datetime | None:
        record = await self._latest_record(statistic_id)
        if record is None:
            return None
        end = _to_datetime(record.get("end")) or _to_datetime(record.get("start"))
        return end

    async def update_all(self, last_data: RawData, start_date: date | datetime | None = None) -> None:
        consumption = last_data.consumption.last_30_days_hourly
        if consumption is None or not consumption.entries:
            return
        zones = self._zone_map(consumption)
        all_stat_ids = await self.prepare_stats_ids(zones)
        if not all_stat_ids:
            return
        now = self._now()
        today = today_warsaw(now)
        need_range = start_date is not None or not all(
            self.are_stats_up_to_date(info["last_stats_end"]) for info in all_stat_ids.values()
        )
        consumption_entries = list(consumption.entries)
        consumption_zones = dict(consumption.zone_names)
        generation_dataset = last_data.generation.last_30_days_hourly
        generation_entries: list[HourlyEntry] = []
        generation_zones: dict[str, str] = {}
        generation_available = False
        if self.show_generation or self.show_balanced:
            if generation_dataset is not None and generation_dataset.entries:
                generation_available = True
                generation_entries = list(generation_dataset.entries)
                generation_zones = dict(generation_dataset.zone_names)

        if need_range:
            if start_date is None:
                start_day = (today - timedelta(days=365)).replace(day=1)
            elif isinstance(start_date, datetime):
                start_day = start_date.date()
            else:
                start_day = start_date
            if start_day <= today:
                consumption_range = await self.client.async_get_range(DataKind.CONSUMPTION, start_day, today)
                if consumption_range is not None and consumption_range.entries:
                    consumption_entries = list(consumption_range.entries)
                    consumption_zones = dict(consumption_range.zone_names)
                if self.show_generation or self.show_balanced:
                    generation_range = await self.client.async_get_range(
                        DataKind.GENERATION, start_day, today
                    )
                    if generation_range is not None and generation_range.entries:
                        generation_available = True
                        generation_entries = list(generation_range.entries)
                        generation_zones = dict(generation_range.zone_names)

        consumption_ds = Dataset(entries=consumption_entries, zone_names=consumption_zones)
        generation_ds = Dataset(entries=generation_entries, zone_names=generation_zones)
        sources: dict[str, Dataset | None] = {
            "consumption": consumption_ds,
            "generation": generation_ds if generation_available else None,
        }
        if self.show_balanced:
            if generation_available and generation_ds.entries:
                balanced_c, balanced_g, unpaired = balanced_datasets(consumption_ds, generation_ds)
                if self.health is not None:
                    self.health.unpaired_hours = unpaired
                sources["balanced_consumption"] = balanced_c
                sources["balanced_generation"] = balanced_g
            else:
                sources["balanced_consumption"] = None
                sources["balanced_generation"] = None

        errors: list[str] = []
        for statistic_id, info in all_stat_ids.items():
            source = sources.get(info["data_source"])
            if source is None or not source.entries:
                continue
            last_stats_time: datetime | None = None
            initial_sum = 0.0
            if start_date is not None:
                previous = await self._previous_record(statistic_id, source.entries[0])
                if previous is not None:
                    raw_sum = previous.get("sum")
                    if isinstance(raw_sum, (int, float)):
                        initial_sum = float(raw_sum)
            else:
                latest = await self._latest_record(statistic_id)
                if latest is not None:
                    last_stats_time = _to_datetime(latest.get("start"))
                    raw_sum = latest.get("sum")
                    if isinstance(raw_sum, (int, float)):
                        initial_sum = float(raw_sum)
            try:
                await self.update_stats(
                    statistic_id,
                    info["name"],
                    initial_sum,
                    last_stats_time,
                    info["zone"],
                    source.entries,
                )
            except Exception as err:
                reason = type(err).__name__
                errors.append(reason)
                _LOGGER.warning("Statistics update failed for one series (%s)", reason)
        if errors:
            raise HomeAssistantError("statistics_update_failed")

    async def update_stats(
        self,
        statistic_id: str,
        statistic_name: str,
        initial_sum: float,
        last_stats_time: datetime | None,
        zone_id: str | None,
        raw_data: list[HourlyEntry],
    ) -> None:
        metadata: StatisticMetaData = {
            "has_mean": False,
            "has_sum": True,
            "name": statistic_name,
            "source": STATISTICS_DOMAIN,
            "statistic_id": statistic_id,
            "unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
            "mean_type": StatisticMeanType.NONE,
            "unit_class": "energy",
        }
        current_sum = initial_sum
        statistic_data: list[Any] = []
        cutoff = as_utc(last_stats_time) if last_stats_time is not None else None
        for raw_hour, start in zip(raw_data, self.get_times(raw_data), strict=True):
            if cutoff is not None and as_utc(start) <= cutoff:
                continue
            usage = raw_hour.ec
            if zone_id is not None and raw_hour.zone != zone_id:
                usage = 0.0
            current_sum += usage
            statistic_data.append({"start": start, "state": usage, "sum": current_sum})
        if statistic_data:
            async_add_external_statistics(self.hass, metadata, statistic_data)
        _LOGGER.debug("Updated %d statistics entries", len(statistic_data))

    @staticmethod
    def get_time(raw_hour: HourlyEntry | dict[str, Any]) -> datetime:
        if isinstance(raw_hour, HourlyEntry):
            date_value = raw_hour.date
            hour_value = raw_hour.hour
        else:
            date_value = str(raw_hour["Date"])
            hour_value = int(raw_hour["Hour"])
        hour = hour_value - 1
        return datetime.strptime(f"{date_value} {hour:02d}:00", "%Y-%m-%d %H:%M").replace(tzinfo=WARSAW)

    @classmethod
    def get_times(cls, raw_data: list[HourlyEntry]) -> list[datetime]:
        times: list[datetime] = []
        previous: datetime | None = None
        for raw_hour in raw_data:
            current = cls.get_time(raw_hour)
            if previous is not None and as_utc(current) <= as_utc(previous):
                folded = current.replace(fold=1)
                if as_utc(folded) > as_utc(previous):
                    current = folded
            times.append(current)
            previous = current
        return times

    async def get_stats(self, raw_data: list[HourlyEntry], statistic_id: str) -> dict[str, Any]:
        from homeassistant.components.recorder.statistics import statistics_during_period

        if not raw_data:
            return {}
        return await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            self.get_time(raw_data[0]),
            None,
            [statistic_id],
            "hour",
            None,
            {"state", "sum"},
        )

    @staticmethod
    async def manually_update(hass: HomeAssistant, entry: Any, start_date: date) -> None:
        conflict = StatisticsUpdater.statistics_conflict(hass, entry)
        if conflict is not None:
            raise HomeAssistantError("statistics_conflict")
        coordinator = entry.runtime_data.coordinator
        data = await coordinator.client.async_fetch()
        updater = StatisticsUpdater(hass, coordinator.client, entry)
        await updater.update_all(data, start_date=start_date if isinstance(start_date, date) else None)

    @staticmethod
    def balanced_sensor_types() -> set[str]:
        return {
            TYPE_BALANCED_DAILY,
            TYPE_BALANCED_MONTHLY,
            TYPE_BALANCED_YEARLY,
            TYPE_BALANCED_LAST_12_MONTHS,
        }
