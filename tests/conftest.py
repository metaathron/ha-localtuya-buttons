"""Shared fixtures for the LocalTuya Buttons tests."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.localtuya_buttons.const import (
    CONF_BUTTONS,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DP,
    CONF_EVENT_TYPE,
    CONF_ID,
    CONF_NAME,
    CONF_REGISTRY_ID,
    CONF_VALUE,
    DOMAIN,
    LOCALTUYA_DOMAIN,
)
from custom_components.localtuya_buttons.util import EVENT_TYPE_PRESS

EVENT = "localtuya_device_dp_triggered"
TUYA_ID = "bfa1b2c3d4"


def button(button_id: str, name: str, dp: str, **values: Any) -> dict[str, Any]:
    """Return a stored button."""
    return {
        CONF_ID: button_id,
        CONF_NAME: name,
        CONF_DP: dp,
        CONF_VALUE: "scene",
        CONF_EVENT_TYPE: EVENT_TYPE_PRESS,
        CONF_DEVICE_ID: TUYA_ID,
        CONF_DEVICE_NAME: "Kitchen switch",
        CONF_REGISTRY_ID: "",
        **values,
    }


async def press(hass: HomeAssistant, dp: str, value: str, device_id: str) -> None:
    """Fire the event LocalTuya sends when a datapoint changes."""
    hass.bus.async_fire(EVENT, {"device_id": device_id, "dp": dp, "value": value})
    await hass.async_block_till_done()


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add the entry to Home Assistant and set it up."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.fixture
def entry() -> MockConfigEntry:
    """A configured entry (not yet added to hass)."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="LocalTuya Buttons",
        version=3,
        options={CONF_BUTTONS: [button("b1", "Dinner", "1")]},
    )


@pytest.fixture
def tuya_device(hass: HomeAssistant) -> dr.DeviceEntry:
    """A switch that belongs to LocalTuya."""
    localtuya = MockConfigEntry(domain=LOCALTUYA_DOMAIN)
    localtuya.add_to_hass(hass)
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=localtuya.entry_id,
        identifiers={(LOCALTUYA_DOMAIN, f"local_{TUYA_ID}")},
        name="Hall switch",
    )


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Allow Home Assistant to load custom_components in every test."""
