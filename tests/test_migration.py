"""Drop-in migration, entity/device takeover, YAML shim and rollback tests."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from custom_components.better_tauron_elicznik import issues
from custom_components.better_tauron_elicznik import migration
from custom_components.better_tauron_elicznik.const import (
    CONF_METER_ID,
    CONST_URL_SERVICE,
    DATA_YAML_BLOCKS,
    DOMAIN,
    ORIGINAL_DOMAIN,
)
from custom_components.better_tauron_elicznik.migration import (
    async_adopt_original_entities,
    async_find_original_yaml,
    async_update_original_and_yaml_issues,
    importable_original_entries,
    importable_yaml_blocks,
    infer_options_from_monitored,
    redacted_yaml_snippet,
)
from custom_components.better_tauron_elicznik.parsing import YamlBlock
from custom_components.better_tauron_elicznik.store import SessionStore
from tests.const import COOKIE_NAME, COOKIE_VALUE, DEFAULT_OPTIONS, ENTRY_DATA, METER_ID, PASSWORD, USERNAME
from tests.harness import MockConfigEntry

pytestmark = pytest.mark.usefixtures("recorder_mock")


def old_entry(*, disabled: bool = True) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=ORIGINAL_DOMAIN,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, "store_statistics": True},
        title="eLicznik Home",
    )
    entry.disabled_by = ConfigEntryDisabler.USER if disabled else None
    return entry


def new_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options=dict(DEFAULT_OPTIONS),
        title="eLicznik Home",
    )


def add_original_entities(hass: HomeAssistant, original: MockConfigEntry, *, unique_prefix: str = f"tauron-{METER_ID}-") -> tuple[str, str]:
    registry = er.async_get(hass)
    sensor_id = registry.async_get_or_create(
        "sensor",
        ORIGINAL_DOMAIN,
        f"{unique_prefix}consumption_daily",
        config_entry=original,
        suggested_object_id="tauron_daily",
    ).entity_id
    reading_id = registry.async_get_or_create(
        "sensor",
        ORIGINAL_DOMAIN,
        f"{unique_prefix}consumption_reading",
        config_entry=original,
        suggested_object_id="tauron_reading",
    ).entity_id
    dr.async_get(hass).async_get_or_create(
        config_entry_id=original.entry_id,
        identifiers={(ORIGINAL_DOMAIN, METER_ID)},
        name="Tauron meter",
        manufacturer="TAURON",
    )
    return sensor_id, reading_id


async def test_adopt_moves_config_entry_entities_and_device_preserving_ids(hass: HomeAssistant, monkeypatch) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    sensor_id, reading_id = add_original_entities(hass, original)
    registry = er.async_get(hass)
    registry.async_update_entity(sensor_id, name="My custom name")
    new = new_entry()
    new.add_to_hass(hass)
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))

    await async_adopt_original_entities(hass, new)

    sensor = registry.async_get(sensor_id)
    assert sensor is not None
    assert sensor.platform == DOMAIN
    assert sensor.config_entry_id == new.entry_id
    assert sensor.unique_id == f"tauron-{METER_ID}-consumption_daily"
    assert sensor.name == "My custom name"
    assert registry.async_get(reading_id).platform == DOMAIN
    device = dr.async_entries_for_config_entry(dr.async_get(hass), new.entry_id)
    assert len(device) == 1
    assert device[0].identifiers == {(DOMAIN, METER_ID)}
    assert dr.async_entries_for_config_entry(dr.async_get(hass), original.entry_id) == []


async def test_adopt_never_takes_active_original_while_installed(hass: HomeAssistant, monkeypatch) -> None:
    original = old_entry(disabled=False)
    original.add_to_hass(hass)
    sensor_id, _ = add_original_entities(hass, original)
    new = new_entry()
    new.add_to_hass(hass)
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))
    await async_adopt_original_entities(hass, new)
    assert er.async_get(hass).async_get(sensor_id).platform == ORIGINAL_DOMAIN
    assert er.async_get(hass).async_get(sensor_id).config_entry_id == original.entry_id


async def test_yaml_unique_ids_are_rewritten_and_collision_keeps_new_entity(
    hass: HomeAssistant, monkeypatch
) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    yaml_sensor_id, _ = add_original_entities(hass, original, unique_prefix=f"tauron-yaml-{METER_ID}-")
    new = new_entry()
    new.add_to_hass(hass)
    registry = er.async_get(hass)
    # The new entry already owns the reading entity (unique id collision): it must win.
    existing = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"tauron-{METER_ID}-consumption_reading",
        config_entry=new,
        suggested_object_id="new_reading_wins",
    )
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))
    await async_adopt_original_entities(hass, new)
    moved = registry.async_get(yaml_sensor_id)
    assert moved is not None
    assert moved.platform == DOMAIN
    assert moved.unique_id == f"tauron-{METER_ID}-consumption_daily"
    assert moved.entity_id == yaml_sensor_id
    conflict = registry.async_get(f"tauron-{METER_ID}-consumption_reading") if False else registry.async_get(existing.entity_id)
    assert conflict is not None
    assert conflict.config_entry_id == new.entry_id


async def test_session_store_copied_without_touching_original(hass: HomeAssistant, monkeypatch, hass_storage) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    old_key = f"tauron_amiplus_session_data_{original.entry_id}_{slugify(CONST_URL_SERVICE)}"
    old_store: Store[dict] = Store(hass, 1, old_key)
    legacy = {
        COOKIE_NAME: COOKIE_VALUE,
        "asp.net_sessionid": "asp-session-not-real",
        "KEYCLOAK_IDENTITY": "oidc-token-not-real",
    }
    await old_store.async_save({"cookies": legacy})
    new = new_entry()
    new.add_to_hass(hass)
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))
    await async_adopt_original_entities(hass, new)
    assert await SessionStore(hass, new.entry_id).async_load_cookies() == {
        COOKIE_NAME: COOKIE_VALUE,
        "asp.net_sessionid": "asp-session-not-real",
    }
    assert (await old_store.async_load())["cookies"] == legacy


async def test_rollback_on_remove_restores_original_registry_and_enables_it(
    hass: HomeAssistant, monkeypatch
) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    sensor_id, reading_id = add_original_entities(hass, original)
    new = new_entry()
    new.add_to_hass(hass)
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))
    await async_adopt_original_entities(hass, new)
    assert er.async_get(hass).async_get(sensor_id).platform == DOMAIN

    # Patch setup of the original so re-enabling it does not try to load removed upstream code.
    hass.config_entries.async_schedule_reload = AsyncMock()  # type: ignore[method-assign]
    await hass.config_entries.async_remove(new.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get(sensor_id) is not None
    assert registry.async_get(sensor_id).platform == ORIGINAL_DOMAIN
    assert registry.async_get(sensor_id).config_entry_id == original.entry_id
    assert registry.async_get(reading_id).platform == ORIGINAL_DOMAIN
    devices = dr.async_get(hass)
    original_devices = dr.async_entries_for_config_entry(devices, original.entry_id)
    assert len(original_devices) == 1
    assert original_devices[0].identifiers == {(ORIGINAL_DOMAIN, METER_ID)}
    assert original_devices[0].disabled_by is None
    assert original.disabled_by is None


async def test_adopt_with_yaml_unique_id_can_be_adopted_later_when_unloaded(hass: HomeAssistant, monkeypatch) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    yaml_sensor_id, _ = add_original_entities(hass, original, unique_prefix=f"tauron-yaml-{METER_ID}-")
    new = new_entry()
    new.add_to_hass(hass)
    monkeypatch.setattr(migration, "async_original_installed", AsyncMock(return_value=True))
    await async_adopt_original_entities(hass, new)
    moved = er.async_get(hass).async_get(yaml_sensor_id)
    assert moved.platform == DOMAIN
    assert moved.unique_id == f"tauron-{METER_ID}-consumption_daily"


async def test_importable_originals_excludes_meters_already_imported(hass: HomeAssistant) -> None:
    original = old_entry(disabled=False)
    original.add_to_hass(hass)
    assert [entry.entry_id for entry in importable_original_entries(hass)] == [original.entry_id]
    new = new_entry()
    new.add_to_hass(hass)
    assert importable_original_entries(hass) == []


async def test_yaml_block_detection_redaction_and_issues(hass: HomeAssistant) -> None:
    config = {
        "sensor": [
            {
                "platform": ORIGINAL_DOMAIN,
                CONF_METER_ID: METER_ID,
                CONF_USERNAME: USERNAME,
                CONF_PASSWORD: PASSWORD,
                "monitored_variables": ["consumption_daily", "generation_daily", "balanced_yearly", "consumption_last_12_months"],
            }
        ]
    }
    blocks = async_find_original_yaml(hass, config)
    assert len(blocks) == 1
    block = blocks[0]
    assert block.platform == ORIGINAL_DOMAIN
    assert block.file == "configuration.yaml"
    snippet = redacted_yaml_snippet(block)
    assert USERNAME not in snippet
    assert PASSWORD not in snippet
    assert METER_ID not in snippet
    assert "tauron_amiplus" in snippet
    assert "<redacted>" in snippet
    options = infer_options_from_monitored(block.config["monitored_variables"])
    assert options["show_generation_sensors"] is True
    assert options["show_balanced_sensors"] is True
    assert options["show_balanced_year_sensors"] is True
    assert options["show_12_months_sensors"] is True
    assert options["store_statistics"] is True
    assert [item.config[CONF_METER_ID] for item in importable_yaml_blocks(hass)] == [METER_ID]

    new = new_entry()
    new.add_to_hass(hass)
    async_update_original_and_yaml_issues(hass, new)
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, issues.issue_id(issues.YAML_BLOCK, new.entry_id)
    )
    assert issue is not None
    assert USERNAME not in str(issue.translation_placeholders)
    assert PASSWORD not in str(issue.translation_placeholders)
    hass.data[DATA_YAML_BLOCKS] = []
    async_update_original_and_yaml_issues(hass, new)
    assert ir.async_get(hass).async_get_issue(
        DOMAIN, issues.issue_id(issues.YAML_BLOCK, new.entry_id)
    ) is None


async def test_original_left_and_conflict_issues_follow_original_state(hass: HomeAssistant) -> None:
    original = old_entry(disabled=True)
    original.add_to_hass(hass)
    new = new_entry()
    new.add_to_hass(hass)
    async_update_original_and_yaml_issues(hass, new)
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, issues.issue_id(issues.ORIGINAL_LEFT, new.entry_id)) is not None
    assert registry.async_get_issue(DOMAIN, issues.issue_id(issues.ORIGINAL_CONFLICT, new.entry_id)) is None
    original.disabled_by = None
    async_update_original_and_yaml_issues(hass, new)
    assert registry.async_get_issue(DOMAIN, issues.issue_id(issues.ORIGINAL_LEFT, new.entry_id)) is None
    assert registry.async_get_issue(DOMAIN, issues.issue_id(issues.ORIGINAL_CONFLICT, new.entry_id)) is not None


async def test_yaml_platform_orphan_entities_adopt_when_unloaded(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    new = new_entry()
    new.add_to_hass(hass)
    registry = er.async_get(hass)
    orphan = registry.async_get_or_create(
        "sensor",
        ORIGINAL_DOMAIN,
        f"tauron-yaml-{METER_ID}-consumption_daily",
        config_entry=None,
        suggested_object_id="tauron_daily",
    )
    # While the legacy YAML block is still configured, adoption waits.
    hass.data[DATA_YAML_BLOCKS] = [
        YamlBlock(key="sensor", config={CONF_METER_ID: METER_ID}, file="configuration.yaml", line="1")
    ]
    await async_adopt_original_entities(hass, new)
    still = registry.async_get(orphan.entity_id)
    assert still is not None
    assert still.platform == ORIGINAL_DOMAIN
    assert still.config_entry_id is None
    hass.data[DATA_YAML_BLOCKS] = []
    # A loaded legacy entity source also makes adoption wait.
    sources = {orphan.entity_id: "tauron_amiplus"}
    monkeypatch.setattr(migration, "entity_sources", lambda hass: sources)
    await async_adopt_original_entities(hass, new)
    assert registry.async_get(orphan.entity_id).platform == ORIGINAL_DOMAIN
    # A restored unavailable state without a loaded source (normal after restart) adopts.
    sources.clear()
    hass.states.async_set(orphan.entity_id, "unavailable", {"restored": True})
    await async_adopt_original_entities(hass, new)
    moved = registry.async_get(orphan.entity_id)
    assert moved is not None
    assert moved.platform == DOMAIN
    assert moved.config_entry_id == new.entry_id
    assert moved.unique_id == f"tauron-{METER_ID}-consumption_daily"
    assert moved.entity_id == orphan.entity_id

    # A target unique ID already owned by the new entry wins; the orphan row is skipped.
    orphan_gen = registry.async_get_or_create(
        "sensor",
        ORIGINAL_DOMAIN,
        f"tauron-yaml-{METER_ID}-generation_daily",
        config_entry=None,
        suggested_object_id="tauron_gen",
    )
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"tauron-{METER_ID}-generation_daily",
        config_entry=new,
        suggested_object_id="new_gen",
    )
    await async_adopt_original_entities(hass, new)
    assert registry.async_get(orphan_gen.entity_id).platform == ORIGINAL_DOMAIN

    # Registry update ValueError is tolerated on the YAML path too.
    orphan_read = registry.async_get_or_create(
        "sensor",
        ORIGINAL_DOMAIN,
        f"tauron-yaml-{METER_ID}-consumption_reading",
        config_entry=None,
        suggested_object_id="tauron_reading_yaml",
    )
    with patch.object(er.EntityRegistry, "async_update_entity_platform", side_effect=ValueError("bad")):
        await async_adopt_original_entities(hass, new)
    assert registry.async_get(orphan_read.entity_id).platform == ORIGINAL_DOMAIN
