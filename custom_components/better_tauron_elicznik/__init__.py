"""Better Tauron eLicznik integration setup, unload, removal and discovery."""
from __future__ import annotations

import logging

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from . import issues
from .cache import CacheStore
from .client import TauronClient
from .const import CONF_METER_ID, DOMAIN, PLATFORMS
from .coordinator import TauronCoordinator
from .diagnostics import async_get_config_entry_diagnostics
from .migration import (
    async_adopt_original_entities,
    async_find_original_yaml,
    async_restore_original_on_remove,
    async_update_original_and_yaml_issues,
    importable_original_entries,
    importable_yaml_blocks,
    yaml_block_meter_id,
)
from .models import HealthState
from .services import async_register_services
from .store import SessionStore, ThrottleStore
from .types import TauronConfigEntry, TauronRuntimeData

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
__all__ = ["CONFIG_SCHEMA", "async_get_config_entry_diagnostics", "async_setup", "async_setup_entry"]


def _async_notify_issues(hass: HomeAssistant, changed: ConfigEntry) -> None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        async_update_original_and_yaml_issues(hass, entry)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_find_original_yaml(hass, dict(config))
    async_register_services(hass)

    @callback
    def original_changed(change: ConfigEntryChange, changed: ConfigEntry) -> None:
        if changed.domain == "tauron_amiplus":
            _async_notify_issues(hass, changed)

    unsub = async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, original_changed)
    hass.data.setdefault(f"{DOMAIN}_unsub", []).append(unsub)

    for original in importable_original_entries(hass):
        try:
            discovery_flow.async_create_flow(
                hass,
                DOMAIN,
                context={"source": "integration_discovery"},
                data={"entry_id": original.entry_id},
            )
        except Exception:
            _LOGGER.debug("Could not start discovery flow for an original entry")
    for block in importable_yaml_blocks(hass):
        meter_id = yaml_block_meter_id(block)
        if meter_id is None:
            continue
        try:
            discovery_flow.async_create_flow(
                hass,
                DOMAIN,
                context={"source": "integration_discovery"},
                data={"yaml_block": meter_id},
            )
        except Exception:
            _LOGGER.debug("Could not start discovery flow for a legacy YAML block")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TauronConfigEntry) -> bool:
    await async_adopt_original_entities(hass, entry)
    async_update_original_and_yaml_issues(hass, entry)

    username = str(entry.data.get(CONF_USERNAME) or "")
    password = str(entry.data.get(CONF_PASSWORD) or "")
    meter_id = str(entry.data.get(CONF_METER_ID) or "")
    health = HealthState()
    session_store = SessionStore(hass, entry.entry_id)
    throttle_store = ThrottleStore(hass, entry.entry_id)
    cache_store = CacheStore(hass, entry.entry_id)
    client = TauronClient(
        hass,
        entry.entry_id,
        username,
        password,
        meter_id,
        dict(entry.options),
        session_store=session_store,
        throttle_store=throttle_store,
        cache_store=cache_store,
        health=health,
    )
    coordinator = TauronCoordinator(hass, entry, client, health)
    entry.runtime_data = TauronRuntimeData(coordinator=coordinator)
    entry.async_on_unload(client.auth.async_close)
    await client.async_initialize()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    entry.async_create_background_task(
        hass,
        coordinator.async_refresh_initial(),
        f"{DOMAIN}_{entry.entry_id}_initial_refresh",
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TauronConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TauronConfigEntry) -> None:
    # Move adopted entities/device back before HA clears our entry's registry rows.
    await async_restore_original_on_remove(hass, entry)
    issues.async_delete_entry_issues(hass, entry.entry_id)
    await SessionStore(hass, entry.entry_id).async_clear()
    await ThrottleStore(hass, entry.entry_id).async_clear()
    await CacheStore(hass, entry.entry_id).async_clear()


async def async_reload_entry(hass: HomeAssistant, entry: TauronConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return entry.version <= 1
