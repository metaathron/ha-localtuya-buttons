"""Tests for the config and options flow."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.localtuya_buttons.const import (
    CONF_BUTTONS,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DP,
    CONF_EVENT_NAMES,
    CONF_EVENT_TYPE,
    CONF_NAME,
    CONF_REGISTRY_ID,
    CONF_VALUE,
    DOMAIN,
)
from custom_components.localtuya_buttons.util import (
    EVENT_TYPE_MULTI_PRESS,
    EVENT_TYPE_PRESS,
)

from .conftest import EVENT, TUYA_ID, press

SETUP = "custom_components.localtuya_buttons.async_setup_entry"

MANUAL_INPUT = {"name": "Dinner", "device_id": TUYA_ID, "dp": "1", "value": "scene"}


async def _start_flow(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    return result["flow_id"]


async def _choose(manager: Any, flow_id: str, step: str) -> ConfigFlowResult:
    return await manager.async_configure(flow_id, {"next_step_id": step})


async def test_manual_button(hass: HomeAssistant) -> None:
    """A button can be entered by hand."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    result = await _choose(flow, flow_id, "manual")
    assert result["step_id"] == "manual"
    result = await flow.async_configure(flow_id, MANUAL_INPUT)
    assert result["type"] is FlowResultType.MENU

    with patch(SETUP, return_value=True):
        result = await _choose(flow, flow_id, "finish")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (button,) = result["options"][CONF_BUTTONS]
    assert button[CONF_NAME] == "Dinner"
    assert button[CONF_DEVICE_ID] == TUYA_ID
    assert button[CONF_EVENT_TYPE] == EVENT_TYPE_PRESS


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"name": " "}, {"name": "name_required"}),
        ({"device_id": ""}, {"device": "device_required"}),
        ({"dp": " "}, {"dp": "dp_required"}),
    ],
)
async def test_manual_errors_and_recovery(
    hass: HomeAssistant, changes: dict[str, str], errors: dict[str, str]
) -> None:
    """Missing values are shown on the form and can be corrected."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    await _choose(flow, flow_id, "manual")
    result = await flow.async_configure(flow_id, {**MANUAL_INPUT, **changes})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors
    result = await flow.async_configure(flow_id, MANUAL_INPUT)
    assert result["type"] is FlowResultType.MENU


async def test_duplicate_button(hass: HomeAssistant) -> None:
    """The same signal cannot be added twice."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    await _choose(flow, flow_id, "manual")
    await flow.async_configure(flow_id, MANUAL_INPUT)
    await _choose(flow, flow_id, "manual")
    result = await flow.async_configure(flow_id, {**MANUAL_INPUT, "name": "Other"})
    assert result["errors"] == {"dp": "duplicate_button"}


async def test_learn_button(hass: HomeAssistant, tuya_device: dr.DeviceEntry) -> None:
    """A pressed button is recognised together with its device."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    result = await _choose(flow, flow_id, "learn")
    assert result["type"] is FlowResultType.SHOW_PROGRESS

    # Without a device ID nobody could tell which switch was pressed.
    hass.bus.async_fire("localtuya_device_dp_triggered", {"dp": "9", "value": "x"})
    await press(hass, "3", "double_click", TUYA_ID)

    result = await flow.async_configure(flow_id)
    assert result["step_id"] == "name"
    assert result["description_placeholders"] == {
        "device": "Hall switch",
        "device_id": TUYA_ID,
        "dp": "3",
        "value": "double_click",
    }
    await flow.async_configure(flow_id, {"name": "Lights"})
    with patch(SETUP, return_value=True):
        result = await _choose(flow, flow_id, "finish")

    (button,) = result["options"][CONF_BUTTONS]
    assert button[CONF_DP] == "3"
    assert button[CONF_VALUE] == "double_click"
    assert button[CONF_EVENT_TYPE] == EVENT_TYPE_MULTI_PRESS
    assert button[CONF_DEVICE_NAME] == "Hall switch"
    assert button[CONF_REGISTRY_ID] == tuya_device.id


async def test_learn_timeout(hass: HomeAssistant) -> None:
    """The user is told when no button was pressed."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    with patch("custom_components.localtuya_buttons.config_flow.LEARN_TIMEOUT", 0):
        await _choose(flow, flow_id, "learn")
        await hass.async_block_till_done()
    result = await flow.async_configure(flow_id)
    assert result["step_id"] == "learn_timeout"


async def test_single_instance(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """One entry holds all buttons."""
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow_removes_button(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Buttons can be removed later."""
    entry.add_to_hass(hass)
    options = hass.config_entries.options
    flow_id = (await options.async_init(entry.entry_id))["flow_id"]
    await _choose(options, flow_id, "remove")
    await options.async_configure(flow_id, {"buttons": ["b1"]})
    result = await _choose(options, flow_id, "finish")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BUTTONS] == []


async def test_options_flow_settings(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """The cloud can be turned off without touching the buttons."""
    entry.add_to_hass(hass)
    options = hass.config_entries.options
    flow_id = (await options.async_init(entry.entry_id))["flow_id"]
    result = await _choose(options, flow_id, "settings")
    assert result["data_schema"]({}) == {"cloud": True, "duplicate_window": 1.0}
    await options.async_configure(flow_id, {"cloud": False, "duplicate_window": 2.5})
    result = await _choose(options, flow_id, "finish")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.options[CONF_BUTTONS]) == 1
    assert entry.options["cloud"] is False
    assert entry.options["duplicate_window"] == 2.5


async def test_closed_dialog_stops_learning(
    hass: HomeAssistant, recwarn: pytest.WarningsRecorder
) -> None:
    """Closing the dialog ends the wait for a press and cleans up."""
    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    await _choose(flow, flow_id, "learn")
    assert "localtuya_device_dp_triggered" in hass.bus.async_listeners()
    flow.async_abort(flow_id)
    await hass.async_block_till_done()
    assert "localtuya_device_dp_triggered" not in hass.bus.async_listeners()
    assert not [w for w in recwarn if "never awaited" in str(w.message)]


async def test_rejected_sensor_stays_ignored(hass: HomeAssistant) -> None:
    """A thermometer does not win again with the next reading."""

    def ignored(dp: str, value: str, device_id: str) -> None:
        # Not press(), which would wait until learn mode gives up.
        hass.bus.async_fire(EVENT, {"device_id": device_id, "dp": dp, "value": value})

    flow = hass.config_entries.flow
    flow_id = await _start_flow(hass)
    await _choose(flow, flow_id, "learn")
    await press(hass, "5", "21.5", "thermometer")
    result = await flow.async_configure(flow_id)
    assert result["description_placeholders"]["value"] == "21.5"

    await flow.async_configure(flow_id, {"retry": True})
    ignored("5", "21.6", "thermometer")
    await press(hass, "1", "single_click", TUYA_ID)
    result = await flow.async_configure(flow_id)
    assert result["description_placeholders"]["value"] == "single_click"

    # Another gesture of a rejected button can still be learned.
    await flow.async_configure(flow_id, {"retry": True})
    ignored("1", "single_click", TUYA_ID)
    await press(hass, "1", "double_click", TUYA_ID)
    result = await flow.async_configure(flow_id)
    assert result["description_placeholders"]["value"] == "double_click"


async def test_learn_from_another_event(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Learning listens to the same events as the buttons."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_EVENT_NAMES: ["my_event"]}
    )
    options = hass.config_entries.options
    flow_id = (await options.async_init(entry.entry_id))["flow_id"]
    with patch("custom_components.localtuya_buttons.config_flow.LEARN_TIMEOUT", 0.5):
        await _choose(options, flow_id, "learn")
        hass.bus.async_fire("my_event", {"device_id": "a", "dp": "7", "value": "scene"})
        await hass.async_block_till_done()
    result = await options.async_configure(flow_id)
    assert result["step_id"] == "name"
