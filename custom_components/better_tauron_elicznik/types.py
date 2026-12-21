"""Typed runtime data for Better Tauron eLicznik config entries."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry

if TYPE_CHECKING:
    from .coordinator import TauronCoordinator


@dataclass
class TauronRuntimeData:
    coordinator: "TauronCoordinator"


type TauronConfigEntry = ConfigEntry[TauronRuntimeData]
