"""Side-effect-free redacted diagnostics for Better Tauron eLicznik."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from . import issues
from .const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONF_TARIFF,
    DOMAIN,
    REDACTED,
    SAFE_DIAGNOSTIC_OPTION_KEYS,
)
from .models import Dataset
from .types import TauronConfigEntry

_TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_METER_ID,
    CONF_METER_NAME,
    "title",
    "unique_id",
    "cookies",
    "cookie",
    "password",
    "username",
    "meter_id",
    "meter_name",
}


def _dataset_summary(dataset: Dataset | None) -> dict[str, Any] | None:
    if dataset is None:
        return None
    return {
        "entries": len(dataset.entries),
        "entries_by_kind": True,
        "date_range": dataset.date_range,
        "zones": sorted(dataset.zone_names.values()),
    }


def _bundle_summary(bundle: Any) -> dict[str, Any]:
    return {
        "reading": bundle.reading is not None,
        "daily": _dataset_summary(bundle.daily),
        "daily_date": bundle.daily_date,
        "monthly": _dataset_summary(bundle.monthly),
        "yearly": _dataset_summary(bundle.yearly),
        "month_hourly": _dataset_summary(bundle.month_hourly),
        "last_30_days_hourly": _dataset_summary(bundle.last_30_days_hourly),
        "last_12_months_hourly": _dataset_summary(bundle.last_12_months_hourly),
        "year_hourly": _dataset_summary(bundle.year_hourly),
        "configurable_hourly": _dataset_summary(bundle.configurable_hourly),
    }


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: TauronConfigEntry) -> dict[str, Any]:
    runtime = getattr(entry, "runtime_data", None)
    coordinator = runtime.coordinator if runtime is not None else None
    client = coordinator.client if coordinator is not None else None
    try:
        integration = await async_get_integration(hass, DOMAIN)
        integration_version = str(integration.version) if integration.version is not None else None
    except Exception:
        integration_version = None

    options = {
        key: entry.options.get(key)
        for key in sorted(SAFE_DIAGNOSTIC_OPTION_KEYS)
        if key in entry.options
    }
    if CONF_SHOW_CONFIGURABLE_DATE in entry.options:
        options[CONF_SHOW_CONFIGURABLE_DATE] = entry.options.get(CONF_SHOW_CONFIGURABLE_DATE)

    data = coordinator.data if coordinator is not None else None
    payload: dict[str, Any] = {
        "integration": {"domain": DOMAIN, "version": integration_version},
        "home_assistant": HA_VERSION,
        "config_entry": {
            "version": entry.version,
            "title": REDACTED,
            "unique_id": REDACTED,
            "credentials_present": {
                CONF_USERNAME: bool(entry.data.get(CONF_USERNAME)),
                CONF_PASSWORD: bool(entry.data.get(CONF_PASSWORD)),
                CONF_METER_ID: bool(entry.data.get(CONF_METER_ID)),
            },
            "options": options,
        },
        "tariff": coordinator.current_tariff if coordinator is not None else entry.data.get(CONF_TARIFF),
        "health": coordinator.health_snapshot() if coordinator is not None else None,
        "active_repairs": issues.active_issue_keys(hass, entry.entry_id),
        "session": {
            "restored": bool(client.auth.cookies_restored) if client is not None else False,
            "business_meter": bool(client.auth.is_business) if client is not None else False,
            "throttle_backoff_until": (
                client.auth.throttle_backoff_until.isoformat()
                if client is not None and client.auth.throttle_backoff_until is not None
                else None
            ),
        },
        "cache": client.cache_summary() if client is not None else None,
        "data": (
            {
                "consumption": _bundle_summary(data.consumption),
                "generation": _bundle_summary(data.generation),
                "partial_errors": dict(data.partial_errors),
            }
            if data is not None
            else None
        ),
    }
    return async_redact_data(payload, _TO_REDACT)
