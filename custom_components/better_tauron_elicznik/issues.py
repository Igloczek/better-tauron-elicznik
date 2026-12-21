"""Repairs issue lifecycle for Better Tauron eLicznik (non-fixable warnings/info)."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

API_UNAVAILABLE = "api_unavailable"
RATE_LIMITED = "rate_limited"
STATISTICS_FAILED = "statistics_failed"
STATISTICS_CONFLICT = "statistics_conflict"
ORIGINAL_LEFT = "original_left"
ORIGINAL_CONFLICT = "original_conflict"
YAML_BLOCK = "yaml_block"
ALL_ISSUES = (
    API_UNAVAILABLE,
    RATE_LIMITED,
    STATISTICS_FAILED,
    STATISTICS_CONFLICT,
    ORIGINAL_LEFT,
    ORIGINAL_CONFLICT,
    YAML_BLOCK,
)


def issue_id(key: str, entry_id: str) -> str:
    return f"{key}_{entry_id}"


def async_set_issue(
    hass: HomeAssistant,
    entry_id: str,
    key: str,
    *,
    placeholders: dict[str, str] | None = None,
    persistent: bool = False,
) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id(key, entry_id),
        is_fixable=False,
        is_persistent=persistent,
        severity=ir.IssueSeverity.WARNING,
        translation_key=key,
        translation_placeholders=placeholders or {"name": ""},
        data={"entry_id": entry_id},
    )


def async_delete_issue(hass: HomeAssistant, entry_id: str, key: str) -> None:
    ir.async_delete_issue(hass, DOMAIN, issue_id(key, entry_id))


def async_delete_entry_issues(hass: HomeAssistant, entry_id: str) -> None:
    for key in ALL_ISSUES:
        async_delete_issue(hass, entry_id, key)


def active_issue_keys(hass: HomeAssistant, entry_id: str) -> list[str]:
    registry = ir.async_get(hass)
    keys: set[str] = set()
    suffix = f"_{entry_id}"
    for issue in registry.issues.values():
        if issue.domain != DOMAIN:
            continue
        data = issue.data if isinstance(issue.data, dict) else {}
        if data.get("entry_id") == entry_id or issue.issue_id.endswith(suffix):
            if issue.translation_key:
                keys.add(issue.translation_key)
    return sorted(keys)


def issue_placeholders(value: Any) -> dict[str, str]:
    return {"name": str(value) if value is not None else ""}
