"""Tests for setting up an entry and for its entities."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.components.event import ATTR_EVENT_TYPE
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.localtuya_buttons.const import (
    CONF_BUTTONS,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_EVENT_TYPE,
    CONF_IDENTIFIERS,
    CONF_REGISTRY_ID,
    CONF_VALUE,
    DOMAIN,
)
from custom_components.localtuya_buttons.util import (
    EVENT_TYPE_MULTI_PRESS,
    EVENT_TYPE_PRESS,
)

from .conftest import EVENT, TUYA_ID, button, press, setup_entry

DINNER = "event.kitchen_switch_dinner"


async def test_setup_and_unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """An entry can be set up and unloaded, and then ignores presses."""
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await press(hass, "1", "scene", TUYA_ID)


async def test_press(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Only the matching device, datapoint and value fire the entity."""
    await setup_entry(hass, entry)
    await press(hass, "1", "scene", "another-switch")
    await press(hass, "2", "scene", TUYA_ID)
    await press(hass, "1", "other", TUYA_ID)
    await press(hass, "1", "scene", "")
    assert hass.states.get(DINNER).state == STATE_UNKNOWN

    await press(hass, "1", "scene", TUYA_ID)
    state = hass.states.get(DINNER)
    assert state.state != STATE_UNKNOWN
    assert state.attributes[ATTR_EVENT_TYPE] == EVENT_TYPE_PRESS


async def test_multi_press_count(hass: HomeAssistant) -> None:
    """A multi press says how many times the button was pressed."""
    values = {CONF_VALUE: "triple", CONF_EVENT_TYPE: EVENT_TYPE_MULTI_PRESS}
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={CONF_BUTTONS: [button("b1", "Dinner", "1", **values)]},
    )
    await setup_entry(hass, entry)
    await press(hass, "1", "triple", TUYA_ID)
    attributes = hass.states.get(DINNER).attributes
    assert attributes["press_count"] == 3
    # The name used before Home Assistant 2026.12.
    assert attributes["multi_press_count"] == 3


async def test_device_is_linked_to_localtuya(
    hass: HomeAssistant, tuya_device: dr.DeviceEntry
) -> None:
    """The device takes its name from LocalTuya and is connected through it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={
            CONF_BUTTONS: [
                button("b1", "Dinner", "1", **{CONF_REGISTRY_ID: tuya_device.id})
            ]
        },
    )
    await setup_entry(hass, entry)
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.name == "Hall switch"
    assert device.serial_number == TUYA_ID
    assert device.via_device_id == tuya_device.id


async def test_removed_button_leaves_nothing_behind(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Removing the last button of a switch removes its entity and device."""
    await setup_entry(hass, entry)
    hass.config_entries.async_update_entry(entry, options={CONF_BUTTONS: []})
    await hass.async_block_till_done()
    assert not er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert not dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)


async def test_migration_from_version_1(
    hass: HomeAssistant, tuya_device: dr.DeviceEntry
) -> None:
    """The device moves from the entry to every button."""
    old = {
        key: value
        for key, value in button("b1", "Dinner", "1").items()
        if key
        not in (CONF_DEVICE_ID, CONF_DEVICE_NAME, CONF_REGISTRY_ID, CONF_EVENT_TYPE)
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        data={
            CONF_DEVICE_ID: TUYA_ID,
            CONF_DEVICE_NAME: "Kitchen switch",
            CONF_IDENTIFIERS: [["localtuya", f"local_{TUYA_ID}"]],
        },
        options={CONF_BUTTONS: [old]},
    )
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert (entry.version, entry.data) == (3, {})
    assert entry.options[CONF_BUTTONS] == [
        button("b1", "Dinner", "1", **{CONF_REGISTRY_ID: tuya_device.id})
    ]


async def test_newer_version_is_not_loaded(hass: HomeAssistant) -> None:
    """An entry from a newer release is left alone."""
    entry = MockConfigEntry(domain=DOMAIN, version=4)
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_device_added_again_to_localtuya(
    hass: HomeAssistant, tuya_device: dr.DeviceEntry
) -> None:
    """The link survives a new registry entry of the same switch."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={
            CONF_BUTTONS: [button("b1", "Dinner", "1", **{CONF_REGISTRY_ID: "gone"})]
        },
    )
    await setup_entry(hass, entry)
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.name == "Hall switch"
    assert device.via_device_id == tuya_device.id


async def test_typed_boolean(hass: HomeAssistant) -> None:
    """A button entered by hand with the value true reacts to a boolean."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={CONF_BUTTONS: [button("b1", "Dinner", "1", **{CONF_VALUE: "true"})]},
    )
    await setup_entry(hass, entry)
    hass.bus.async_fire(EVENT, {"device_id": TUYA_ID, "dp": 1, "value": False})
    await hass.async_block_till_done()
    assert hass.states.get(DINNER).state == STATE_UNKNOWN
    hass.bus.async_fire(EVENT, {"device_id": TUYA_ID, "dp": 1, "value": True})
    await hass.async_block_till_done()
    assert hass.states.get(DINNER).state != STATE_UNKNOWN


async def test_failed_setup_leaves_no_listener(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Nothing keeps handling events of an entry that is not loaded."""
    with patch.object(
        hass.config_entries, "async_forward_entry_setups", side_effect=ValueError
    ):
        await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert EVENT not in hass.bus.async_listeners()
