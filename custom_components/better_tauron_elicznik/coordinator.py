"""Update coordinator for Better Tauron eLicznik."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import issues
from .client import TauronClient
from .const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_TARIFF,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    FAILURE_THRESHOLD,
)
from .exceptions import (
    TauronApiError,
    TauronApiUnavailable,
    TauronAuthError,
    TauronConnectionError,
    TauronConsentError,
    TauronError,
    TauronRateLimitError,
    TauronSchemaError,
    TauronSessionExpired,
)
from .models import HealthState, RawData
from .statistics import StatisticsUpdater

_LOGGER = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TauronCoordinator(DataUpdateCoordinator[RawData]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: TauronClient,
        health: HealthState | None = None,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_UPDATE_INTERVAL,
        )
        self.entry = entry
        self.client = client
        self.health = health or client.health
        self._now = now or _utcnow
        self._last_tariff: str | None = entry.data.get(CONF_TARIFF)

    @property
    def meter_name(self) -> str:
        return str(self.entry.data.get(CONF_METER_NAME) or self.entry.title)

    async def async_refresh_initial(self) -> None:
        """Initial background refresh; expected outages live in diagnostics/Repairs, not logs."""
        await self._async_refresh(log_failures=False)

    def _record_failure(self, err: TauronError, now: datetime) -> None:
        self.health.last_error_reason = err.reason
        self.health.last_error_status = err.status
        self.health.last_error_signature = err.signature
        self.health.consecutive_failures += 1
        self.health.last_attempt_at = now
        _LOGGER.debug(
            "eLicznik update failed: reason=%s status=%s attempts=%s",
            err.reason,
            err.status,
            self.health.consecutive_failures,
        )

    def _record_success(self, data: RawData, now: datetime) -> None:
        self.health.last_error_reason = None
        self.health.last_error_status = None
        self.health.last_error_signature = None
        self.health.consecutive_failures = 0
        self.health.last_success_at = now
        self.health.last_attempt_at = now
        self.health.partial_errors = dict(data.partial_errors)
        self.health.rate_limit_until = None

    async def _async_update_tariff(self, data: RawData) -> None:
        tariff = data.tariff
        if not tariff or tariff == "unknown":
            return
        previous = self._last_tariff
        if previous != tariff and previous not in (None, ""):
            registry = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
                registry.async_update_device(device.id, sw_version=f"Tariff {tariff}")
            _LOGGER.info("TAURON tariff changed; device metadata updated")
        self._last_tariff = tariff

    async def _async_update_statistics(self, data: RawData) -> None:
        if not self.entry.options.get("store_statistics", True):
            issues.async_delete_issue(self.hass, self.entry.entry_id, issues.STATISTICS_CONFLICT)
            return
        conflict = StatisticsUpdater.statistics_conflict(self.hass, self.entry)
        if conflict is not None:
            issues.async_set_issue(
                self.hass,
                self.entry.entry_id,
                issues.STATISTICS_CONFLICT,
                placeholders={"name": self.meter_name},
            )
            return
        issues.async_delete_issue(self.hass, self.entry.entry_id, issues.STATISTICS_CONFLICT)
        updater = StatisticsUpdater(self.hass, self.client, self.entry)
        try:
            await updater.update_all(data)
        except Exception as err:
            reason = err.reason if isinstance(err, TauronError) else type(err).__name__
            self.health.statistics_last_error = reason
            _LOGGER.warning("Statistics update failed (%s)", reason)
            issues.async_set_issue(
                self.hass,
                self.entry.entry_id,
                issues.STATISTICS_FAILED,
                placeholders={"name": self.meter_name},
            )
        else:
            self.health.statistics_last_error = None
            self.health.statistics_last_success_at = self._now()
            issues.async_delete_issue(self.hass, self.entry.entry_id, issues.STATISTICS_FAILED)

    async def _async_update_data(self) -> RawData:
        now = self._now()
        self.health.last_attempt_at = now
        try:
            data = await self.client.async_fetch()
        except TauronAuthError as err:
            self._record_failure(err, now)
            raise ConfigEntryAuthFailed("TAURON eLicznik credentials rejected") from err
        except TauronRateLimitError as err:
            self._record_failure(err, now)
            self.health.rate_limit_until = self.client.auth.throttle_backoff_until
            issues.async_set_issue(
                self.hass,
                self.entry.entry_id,
                issues.RATE_LIMITED,
                placeholders={"name": self.meter_name},
            )
            raise UpdateFailed(f"TAURON eLicznik rate limited: {err.reason}") from err
        except (TauronApiUnavailable, TauronConsentError) as err:
            self._record_failure(err, now)
            issues.async_set_issue(
                self.hass,
                self.entry.entry_id,
                issues.API_UNAVAILABLE,
                placeholders={"name": self.meter_name},
            )
            raise UpdateFailed(f"TAURON eLicznik unavailable: {err.reason}") from err
        except (TauronApiError, TauronSchemaError, TauronConnectionError, TauronSessionExpired) as err:
            self._record_failure(err, now)
            if self.health.consecutive_failures >= FAILURE_THRESHOLD:
                issues.async_set_issue(
                    self.hass,
                    self.entry.entry_id,
                    issues.API_UNAVAILABLE,
                    placeholders={"name": self.meter_name},
                )
            raise UpdateFailed(f"TAURON eLicznik update failed: {err.reason}") from err
        except TauronError as err:
            self._record_failure(err, now)
            if self.health.consecutive_failures >= FAILURE_THRESHOLD:
                issues.async_set_issue(
                    self.hass,
                    self.entry.entry_id,
                    issues.API_UNAVAILABLE,
                    placeholders={"name": self.meter_name},
                )
            raise UpdateFailed(f"TAURON eLicznik error: {err.reason}") from err
        except Exception as err:
            _LOGGER.warning("Unexpected error during eLicznik update (%s)", type(err).__name__)
            self.health.last_error_reason = "unexpected_error"
            self.health.consecutive_failures += 1
            self.health.last_attempt_at = now
            raise UpdateFailed("unexpected_error") from None

        self._record_success(data, now)
        issues.async_delete_issue(self.hass, self.entry.entry_id, issues.API_UNAVAILABLE)
        issues.async_delete_issue(self.hass, self.entry.entry_id, issues.RATE_LIMITED)
        await self._async_update_tariff(data)
        await self._async_update_statistics(data)
        return data

    def health_snapshot(self) -> dict[str, object]:
        return {
            "last_update_success": bool(self.last_update_success),
            "last_success_at": self.health.last_success_at.isoformat() if self.health.last_success_at else None,
            "last_attempt_at": self.health.last_attempt_at.isoformat() if self.health.last_attempt_at else None,
            "last_error_reason": self.health.last_error_reason,
            "last_error_status": self.health.last_error_status,
            "last_error_signature": self.health.last_error_signature,
            "consecutive_failures": self.health.consecutive_failures,
            "partial_errors": dict(self.health.partial_errors),
            "unpaired_hours": self.health.unpaired_hours,
            "rate_limit_until": self.health.rate_limit_until.isoformat() if self.health.rate_limit_until else None,
            "statistics_last_error": self.health.statistics_last_error,
            "statistics_last_success_at": (
                self.health.statistics_last_success_at.isoformat()
                if self.health.statistics_last_success_at
                else None
            ),
            "endpoints": {name: record.as_dict() for name, record in sorted(self.health.endpoints.items())},
        }

    @property
    def current_tariff(self) -> str:
        if self.data is not None and self.data.tariff:
            return self.data.tariff
        return str(self.entry.data.get(CONF_TARIFF) or "unknown")

    @property
    def current_username_present(self) -> bool:
        return bool(self.entry.data.get(CONF_USERNAME))

    def meter_identifier_present(self) -> bool:
        return bool(self.entry.data.get(CONF_METER_ID))
