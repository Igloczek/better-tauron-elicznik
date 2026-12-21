"""Smoke test: package imports and sensor entity registers with HA."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from custom_components.better_tauron_elicznik.const import DOMAIN
from .const import DEFAULT_OPTIONS, ENTRY_DATA
from .harness import MockConfigEntry


async def test_setup_entry_creates_sensors(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=dict(ENTRY_DATA), options=dict(DEFAULT_OPTIONS))
    entry.add_to_hass(hass)
    with patch(
        "custom_components.better_tauron_elicznik.client.TauronClient.async_fetch",
        new=AsyncMock(side_effect=Exception("not used in smoke")),
    ), patch(
        "custom_components.better_tauron_elicznik.client.TauronClient.async_initialize",
        new=AsyncMock(return_value=None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.runtime_data.coordinator is not None
    assert hass.states.async_entity_ids("sensor")
