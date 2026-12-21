"""Drop-in migration from Tauron AMIplus (config entry takeover, rollback, legacy YAML)."""
from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import Iterable
from typing import Any

import yaml
from homeassistant.config import async_hass_config_yaml, config_per_platform, extract_domain_configs
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import entity_sources
from homeassistant.loader import IntegrationNotFound, async_get_integration

from . import issues
from .const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONF_SHOW_GENERATION,
    CONF_STORE_STATISTICS,
    DEFAULT_OPTIONS,
    DOMAIN,
    ORIGINAL_DOMAIN,
    DATA_YAML_BLOCKS,
    SESSION_COOKIE_NAMES,
)
from .parsing import YamlBlock, bounded_meter_name, valid_meter_id
from .store import LegacySessionStore, SessionStore

_LOGGER = logging.getLogger(__name__)
_PLATFORM_DOMAIN = "sensor"
_SECRET_KEYS = {CONF_USERNAME, CONF_PASSWORD, CONF_METER_ID}
_YAML_ALLOWED_PLATFORMS = {ORIGINAL_DOMAIN, DOMAIN}


def entry_data_meter_id(entry: ConfigEntry) -> str | None:
    meter_id = entry.data.get(CONF_METER_ID)
    return str(meter_id) if meter_id else None


def importable_original_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    ours = hass.config_entries.async_entries(DOMAIN, include_ignore=True)
    covered = {meter for entry in ours if (meter := entry_data_meter_id(entry)) is not None}
    return [
        entry
        for entry in hass.config_entries.async_entries(ORIGINAL_DOMAIN, include_ignore=False)
        if (meter := entry_data_meter_id(entry)) is not None and meter not in covered
    ]


def originals_for_meter(hass: HomeAssistant, meter_id: str) -> list[ConfigEntry]:
    return [
        entry
        for entry in hass.config_entries.async_entries(ORIGINAL_DOMAIN)
        if entry_data_meter_id(entry) == meter_id
    ]


async def async_original_installed(hass: HomeAssistant) -> bool:
    try:
        await async_get_integration(hass, ORIGINAL_DOMAIN)
    except IntegrationNotFound:
        return False
    return True


async def async_disable_original(hass: HomeAssistant, original: ConfigEntry) -> None:
    """Disable (never delete/modify) the original entry after the user confirms import."""
    if original.disabled_by is None:
        await hass.config_entries.async_set_disabled_by(original.entry_id, ConfigEntryDisabler.USER)


async def async_copy_original_session(hass: HomeAssistant, entry: ConfigEntry, original: ConfigEntry) -> None:
    """Copy the original session cookies once, if our entry has none yet (old store untouched)."""
    try:
        new_store = SessionStore(hass, entry.entry_id)
        if await new_store.async_load_cookies():
            return
        legacy_cookies = await LegacySessionStore(hass, original.entry_id).async_load_cookies()
        allowlisted = {
            key: value
            for key, value in legacy_cookies.items()
            if key.lower() in SESSION_COOKIE_NAMES
        }
        if allowlisted:
            await new_store.async_save_cookies(allowlisted)
    except Exception:
        _LOGGER.debug("Could not copy legacy TAURON session store")


def _rewrite_entity_unique_id(unique_id: str, meter_id: str) -> str | None:
    if unique_id.startswith(f"tauron-yaml-{meter_id}-"):
        return "tauron-" + unique_id.removeprefix("tauron-yaml-")
    if unique_id.startswith(f"tauron-{meter_id}-"):
        return unique_id
    return None


def _move_entity(
    registry: er.EntityRegistry,
    entry: ConfigEntry,
    reg_entry: er.RegistryEntry,
    target_unique_id: str,
) -> None:
    kwargs: dict[str, Any] = {"new_config_entry_id": entry.entry_id}
    if target_unique_id != reg_entry.unique_id:
        kwargs["new_unique_id"] = target_unique_id
    try:
        registry.async_update_entity_platform(reg_entry.entity_id, DOMAIN, **kwargs)
    except ValueError:
        return
    if reg_entry.disabled_by is er.RegistryEntryDisabler.CONFIG_ENTRY:
        registry.async_update_entity(reg_entry.entity_id, disabled_by=None)


async def _async_adopt_yaml_entities(
    hass: HomeAssistant,
    registry: er.EntityRegistry,
    entry: ConfigEntry,
    meter_id: str,
) -> None:
    """Adopt orphan registry rows from a legacy YAML platform once its entities are unloaded."""
    if yaml_block_for_entry(hass, entry) is not None:
        return
    prefix = f"tauron-yaml-{meter_id}-"
    loaded_entities = entity_sources(hass)
    for reg_entry in list(registry.entities.values()):
        if (
            reg_entry.platform != ORIGINAL_DOMAIN
            or reg_entry.config_entry_id is not None
            or not reg_entry.unique_id.startswith(prefix)
        ):
            continue
        if reg_entry.entity_id in loaded_entities:
            continue
        target_unique_id = "tauron-" + reg_entry.unique_id.removeprefix("tauron-yaml-")
        if registry.async_get_entity_id(reg_entry.domain, DOMAIN, target_unique_id) is not None:
            continue
        _move_entity(registry, entry, reg_entry, target_unique_id)


async def async_adopt_original_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Move device/entity registry ownership from an un-loadable original entry, preserving ids."""
    meter_id = entry_data_meter_id(entry)
    if meter_id is None:
        return
    originals = originals_for_meter(hass, meter_id)
    installed = await async_original_installed(hass)
    importable = [original for original in originals if original.disabled_by is not None or not installed]
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    for original in importable:
        await async_copy_original_session(hass, entry, original)
        for reg_entry in list(er.async_entries_for_config_entry(registry, original.entry_id)):
            if reg_entry.platform != ORIGINAL_DOMAIN:
                continue
            target_unique_id = _rewrite_entity_unique_id(reg_entry.unique_id, meter_id)
            if target_unique_id is None:
                continue
            if registry.async_get_entity_id(reg_entry.domain, DOMAIN, target_unique_id) is not None:
                continue
            _move_entity(registry, entry, reg_entry, target_unique_id)
        for device in list(dr.async_entries_for_config_entry(devices, original.entry_id)):
            identifiers = {
                (DOMAIN, value) if domain == ORIGINAL_DOMAIN else (domain, value)
                for domain, value in device.identifiers
            }
            disabled_by = (
                None if device.disabled_by is dr.DeviceEntryDisabler.CONFIG_ENTRY else device.disabled_by
            )
            try:
                devices.async_update_device(
                    device.id,
                    new_config_entry_id=entry.entry_id,
                    new_identifiers=identifiers,
                    disabled_by=disabled_by,
                )
            except (ValueError, dr.DeviceIdentifierCollisionError, dr.DeviceConnectionCollisionError):
                _LOGGER.debug("Could not take over one device during import")
    await _async_adopt_yaml_entities(hass, registry, entry, meter_id)


async def async_restore_original_on_remove(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Rollback: return registry ownership to the original entry and re-enable it if installed."""
    meter_id = entry_data_meter_id(entry)
    if meter_id is None:
        return
    originals = originals_for_meter(hass, meter_id)
    if not originals:
        return
    original = originals[0]
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    for reg_entry in list(er.async_entries_for_config_entry(registry, entry.entry_id)):
        if reg_entry.platform != DOMAIN:
            continue
        try:
            registry.async_update_entity_platform(
                reg_entry.entity_id,
                ORIGINAL_DOMAIN,
                new_config_entry_id=original.entry_id,
            )
        except ValueError:
            continue
    for device in list(dr.async_entries_for_config_entry(devices, entry.entry_id)):
        identifiers = {
            (ORIGINAL_DOMAIN, value) if domain == DOMAIN else (domain, value)
            for domain, value in device.identifiers
        }
        disabled_by = (
            None if device.disabled_by is dr.DeviceEntryDisabler.CONFIG_ENTRY else device.disabled_by
        )
        try:
            devices.async_update_device(
                device.id,
                new_config_entry_id=original.entry_id,
                new_identifiers=identifiers,
                disabled_by=disabled_by,
            )
        except (ValueError, dr.DeviceIdentifierCollisionError, dr.DeviceConnectionCollisionError):
            continue
    if original.disabled_by is not None and await async_original_installed(hass):
        await hass.config_entries.async_set_disabled_by(original.entry_id, None)


def _location(hass: HomeAssistant, item: Any) -> tuple[str, str]:
    file = getattr(item, "__config_file__", None)
    line = getattr(item, "__line__", None)
    if file is None:
        return "configuration.yaml", "?"
    with contextlib.suppress(ValueError):
        file = os.path.relpath(file, hass.config.config_dir)
    return str(file), "?" if line is None else str(line)


async def async_load_original_yaml(hass: HomeAssistant) -> None:
    """Lazily scan Home Assistant's YAML config when the integration setup did not run."""
    if DATA_YAML_BLOCKS in hass.data:
        return
    try:
        config = await async_hass_config_yaml(hass)
    except Exception:
        _LOGGER.debug("Could not read configuration.yaml for legacy YAML detection")
        hass.data.setdefault(DATA_YAML_BLOCKS, [])
        return
    async_find_original_yaml(hass, dict(config))


def async_find_original_yaml(hass: HomeAssistant, config: dict[str, Any]) -> list[YamlBlock]:
    """Find legacy `sensor: - platform: tauron_amiplus` blocks from HA's loaded config dict."""
    blocks: list[YamlBlock] = []
    sensor_config = {key: config[key] for key in extract_domain_configs(config, _PLATFORM_DOMAIN)}
    if not sensor_config:
        hass.data.setdefault(DATA_YAML_BLOCKS, [])
        return list(hass.data.get(DATA_YAML_BLOCKS, []))
    for platform, item in config_per_platform(sensor_config, _PLATFORM_DOMAIN):
        if platform not in _YAML_ALLOWED_PLATFORMS or not isinstance(item, dict):
            continue
        file, line = _location(hass, item)
        block_config = dict(item)
        block = YamlBlock(
            key=_PLATFORM_DOMAIN,
            config=block_config,
            file=file,
            line=line,
            platform=str(platform),
        )
        blocks.append(block)
    hass.data[DATA_YAML_BLOCKS] = blocks
    return blocks


def yaml_blocks(hass: HomeAssistant) -> list[YamlBlock]:
    blocks = hass.data.get(DATA_YAML_BLOCKS)
    return list(blocks) if isinstance(blocks, list) else []


def yaml_block_meter_id(block: YamlBlock) -> str | None:
    return valid_meter_id(block.config.get(CONF_METER_ID))


def importable_yaml_blocks(hass: HomeAssistant) -> list[YamlBlock]:
    ours = hass.config_entries.async_entries(DOMAIN, include_ignore=True)
    original_meters = {
        meter
        for entry in hass.config_entries.async_entries(ORIGINAL_DOMAIN, include_ignore=True)
        if (meter := entry_data_meter_id(entry)) is not None
    }
    covered = {meter for entry in ours if (meter := entry_data_meter_id(entry)) is not None} | original_meters
    return [
        block
        for block in yaml_blocks(hass)
        if (meter := yaml_block_meter_id(block)) is not None and meter not in covered
    ]


def yaml_block_for_entry(hass: HomeAssistant, entry: ConfigEntry) -> YamlBlock | None:
    meter_id = entry_data_meter_id(entry)
    if meter_id is None:
        return None
    return next((block for block in yaml_blocks(hass) if yaml_block_meter_id(block) == meter_id), None)


def infer_options_from_monitored(monitored_variables: Any) -> dict[str, Any]:
    options: dict[str, Any] = {**DEFAULT_OPTIONS, CONF_STORE_STATISTICS: True}
    variables = (
        [str(item)[:64] for item in monitored_variables[:1000]]
        if isinstance(monitored_variables, list)
        else []
    )
    joined = set(variables)
    options[CONF_SHOW_GENERATION] = any(item.startswith("generation") for item in joined)
    options[CONF_SHOW_BALANCED] = any(item.startswith("balanced") for item in joined)
    options[CONF_SHOW_BALANCED_YEAR] = "balanced_yearly" in joined
    options[CONF_SHOW_12_MONTHS] = any(item.endswith("last_12_months") for item in joined)
    options[CONF_SHOW_CONFIGURABLE] = any("configurable" in item for item in joined)
    options[CONF_SHOW_CONFIGURABLE_DATE] = None
    return options


def entry_data_from_yaml(block: YamlBlock) -> dict[str, Any]:
    config = block.config
    meter_id = valid_meter_id(config.get(CONF_METER_ID)) or ""
    meter_name = bounded_meter_name(config.get(CONF_METER_NAME) or config.get("name") or meter_id, meter_id)
    username = str(config.get(CONF_USERNAME) or "")
    password = str(config.get(CONF_PASSWORD) or "")
    return {
        CONF_USERNAME: username,
        CONF_PASSWORD: password,
        CONF_METER_ID: meter_id,
        CONF_METER_NAME: meter_name,
        "tariff": "unknown",
    }


class _Dumper(yaml.SafeDumper):
    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


def _plain(value: Any, depth: int = 0) -> Any:
    if depth > 8:
        return "<truncated>"
    if isinstance(value, dict):
        return {
            str(k): "<redacted>" if str(k).lower() in _SECRET_KEYS else _plain(v, depth + 1)
            for k, v in list(value.items())[:200]
        }
    if isinstance(value, (list, tuple)):
        return [_plain(v, depth + 1) for v in list(value)[:200]]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:500]


def redacted_yaml_snippet(block: YamlBlock) -> str:
    redacted = {
        str(key): "<redacted>" if str(key).lower() in _SECRET_KEYS else _plain(value, 1)
        for key, value in block.config.items()
    }
    platform = redacted.pop("platform", block.platform)
    ordered = {"platform": platform, **redacted}
    text = yaml.dump({_PLATFORM_DOMAIN: [ordered]}, Dumper=_Dumper, default_flow_style=None, sort_keys=False)
    return f"```yaml\n{text}```"


def async_update_original_and_yaml_issues(hass: HomeAssistant, entry: ConfigEntry) -> None:
    meter_id = entry_data_meter_id(entry)
    if meter_id is None:
        return
    originals = originals_for_meter(hass, meter_id)
    disabled = next((original for original in originals if original.disabled_by is not None), None)
    active = next((original for original in originals if original.disabled_by is None), None)
    if disabled is not None:
        issues.async_set_issue(
            hass,
            entry.entry_id,
            issues.ORIGINAL_LEFT,
            placeholders={"name": entry.title},
        )
    else:
        issues.async_delete_issue(hass, entry.entry_id, issues.ORIGINAL_LEFT)
    if active is not None:
        issues.async_set_issue(
            hass,
            entry.entry_id,
            issues.ORIGINAL_CONFLICT,
            placeholders={"name": entry.title},
        )
    else:
        issues.async_delete_issue(hass, entry.entry_id, issues.ORIGINAL_CONFLICT)
    block = yaml_block_for_entry(hass, entry)
    if block is not None:
        issues.async_set_issue(
            hass,
            entry.entry_id,
            issues.YAML_BLOCK,
            placeholders={
                "name": entry.title,
                "file": block.file,
                "line": block.line,
                "snippet": redacted_yaml_snippet(block),
            },
        )
    else:
        issues.async_delete_issue(hass, entry.entry_id, issues.YAML_BLOCK)


def iter_importable_meters(entries: Iterable[ConfigEntry]) -> list[str]:
    return [meter for entry in entries if (meter := entry_data_meter_id(entry)) is not None]
