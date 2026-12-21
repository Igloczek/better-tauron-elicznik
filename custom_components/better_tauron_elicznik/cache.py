"""Persistent daily cache for complete eLicznik days."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_CACHE_DAYS
from .models import DataKind, Dataset
from .store import STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)
CACHE_STORAGE_VERSION = 1


def meter_tag(meter_id: str) -> str:
    """Non-reversible binding tag stored in cache files instead of the meter id."""
    return hashlib.sha256(f"{DOMAIN}:{meter_id}".encode()).hexdigest()


@dataclass(slots=True)
class DailyDataCache:
    meter_id: str
    consumption: dict[str, Dataset] = field(default_factory=dict)
    generation: dict[str, Dataset] = field(default_factory=dict)
    dirty: bool = False

    def _maps(self, kind: DataKind) -> dict[str, Dataset]:
        return self.consumption if kind == DataKind.CONSUMPTION else self.generation

    def get_day(self, kind: DataKind, day_iso: str) -> Dataset | None:
        return self._maps(kind).get(day_iso)

    def add_day(self, kind: DataKind, day_iso: str, dataset: Dataset) -> None:
        self._maps(kind)[day_iso] = dataset
        self.dirty = True

    def prune_before(self, cutoff_iso: str) -> None:
        for mapping in (self.consumption, self.generation):
            stale = [day for day in mapping if day < cutoff_iso]
            for day in stale:
                mapping.pop(day, None)
                self.dirty = True

    def clear(self) -> None:
        if self.consumption or self.generation:
            self.dirty = True
        self.consumption.clear()
        self.generation.clear()

    def counts(self) -> dict[str, int]:
        return {"consumption": len(self.consumption), "generation": len(self.generation)}

    def span(self) -> dict[str, str] | None:
        days = sorted({*self.consumption, *self.generation})
        if not days:
            return None
        return {"start": days[0], "end": days[-1]}

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CACHE_STORAGE_VERSION,
            "meter_tag": meter_tag(self.meter_id),
            "consumption": {day: dataset.to_cache() for day, dataset in self.consumption.items()},
            "generation": {day: dataset.to_cache() for day, dataset in self.generation.items()},
        }

    @classmethod
    def from_dict(cls, data: Any, meter_id: str) -> DailyDataCache | None:
        if not isinstance(data, dict) or data.get("meter_tag") != meter_tag(meter_id):
            return None
        raw_version = data.get("version", CACHE_STORAGE_VERSION)
        if not isinstance(raw_version, int) or raw_version > CACHE_STORAGE_VERSION:
            return None
        cache = cls(meter_id=meter_id)
        for name, target in (("consumption", cache.consumption), ("generation", cache.generation)):
            raw_map = data.get(name)
            if raw_map is None:
                continue
            if not isinstance(raw_map, dict) or len(raw_map) > MAX_CACHE_DAYS:
                return None
            for day, raw_dataset in raw_map.items():
                if not isinstance(day, str) or len(day) > 10:
                    return None
                dataset = Dataset.from_cache(raw_dataset)
                if dataset is None:
                    return None
                target[day] = dataset
        return cache


class CacheStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry_id}_daily_cache"
        )

    async def async_load(self, meter_id: str) -> DailyDataCache:
        try:
            stored = await self._store.async_load()
        except Exception:
            _LOGGER.warning("Ignoring unreadable Better Tauron eLicznik daily cache")
            return DailyDataCache(meter_id=meter_id)
        cache = DailyDataCache.from_dict(stored, meter_id)
        if cache is None:
            if stored is not None:
                _LOGGER.debug("Ignoring daily cache with a different meter or unusable shape")
            return DailyDataCache(meter_id=meter_id)
        cache.dirty = False
        return cache

    def schedule_save(self, cache: DailyDataCache) -> None:
        self._store.async_delay_save(lambda: cache.to_dict(), 30)
        cache.dirty = False

    async def async_save(self, cache: DailyDataCache) -> None:
        await self._store.async_save(cache.to_dict())
        cache.dirty = False

    async def async_clear(self) -> None:
        try:
            await self._store.async_remove()
        except Exception:
            await self._store.async_save({})
