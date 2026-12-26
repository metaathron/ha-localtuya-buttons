"""Tests of the diagnostics."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.localtuya_buttons.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import TUYA_ID, setup_entry

PRIVATE = (TUYA_ID, "Dinner", "Kitchen")


async def test_diagnostics(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Diagnostics are attached to public issues, so nothing private may leak."""
    await setup_entry(hass, entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diagnostics)
    for private in PRIVATE:
        assert private not in text
    (button,) = diagnostics["entry"]["options"]["buttons"]
    assert (button["dp"], button["value"]) == ("1", "scene")
    assert "localtuya_device_triggered" in diagnostics["event_names"]
