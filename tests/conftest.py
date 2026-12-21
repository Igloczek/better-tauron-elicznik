"""Shared pytest fixtures: load custom_components in every test."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None):
    yield


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters():
    """Skip the harness Bluetooth adapter mocks (unrelated to this cloud integration)."""
    return


@pytest.fixture
def mock_recorder_before_hass(recorder_db_url):
    return recorder_db_url
