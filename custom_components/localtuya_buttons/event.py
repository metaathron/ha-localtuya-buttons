"""Event entities representing individual LocalTuya buttons."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_DEVICE_ID,
    ATTR_DP,
    ATTR_MULTI_PRESS_COUNT,
    ATTR_PRESS_COUNT,
    ATTR_SOURCE,
    ATTR_VALUE,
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
)
from .devices import find_localtuya_device
from .hub import ButtonHub
from .util import (
    EVENT_TYPE_MULTI_PRESS,
    EVENT_TYPE_PRESS,
    SUPPORTED_EVENT_TYPES,
    guess_event_type,
    guess_press_count,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button event entities for the config entry."""
    hub: ButtonHub = entry.runtime_data
    buttons: list[dict[str, Any]] = entry.options.get(CONF_BUTTONS, [])
    async_add_entities(
        LocalTuyaButtonEvent(hass, hub, entry, button) for button in buttons
    )


class LocalTuyaButtonEvent(EventEntity):
    """One physical button (or one gesture of a button) as an event entity."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_device_class = EventDeviceClass.BUTTON

    def __init__(
        self,
        hass: HomeAssistant,
        hub: ButtonHub,
        entry: ConfigEntry,
        button: dict[str, Any],
    ) -> None:
        """Initialise the entity from its stored configuration."""
        self._hub = hub
        self._device_id = str(button.get(CONF_DEVICE_ID) or "")
        self._dp = str(button[CONF_DP])
        self._value = str(button[CONF_VALUE])

        event_type = str(button.get(CONF_EVENT_TYPE) or "")
        if event_type not in SUPPORTED_EVENT_TYPES:
            event_type = guess_event_type(self._value)
        self._event_type = event_type
        self._attr_event_types = [event_type]

        self._attr_name = button[CONF_NAME]
        self._attr_unique_id = f"{entry.entry_id}_{button[CONF_ID]}"
        self._attr_extra_state_attributes = {
            ATTR_DEVICE_ID: self._device_id,
            ATTR_DP: self._dp,
            ATTR_VALUE: self._value,
        }

        self._attr_device_info = build_device_info(hass, button)

    async def async_added_to_hass(self) -> None:
        """Subscribe to presses of this particular button."""
        if not self._device_id:
            # Only reachable for configurations written before the device id
            # became mandatory. Matching is exact, so such a button never fires.
            _LOGGER.warning(
                "Button '%s' has no Tuya device id and will never fire; "
                "remove it and add it again",
                self._attr_name,
            )
        self.async_on_remove(
            self._hub.async_register(
                self._device_id, self._dp, self._value, self._async_handle_press
            )
        )

    @callback
    def _async_handle_press(
        self, device_id: str, dp: str, value: str, source: str
    ) -> None:
        """Fire the event and push the new state."""
        attributes: dict[str, Any] = {
            ATTR_DEVICE_ID: device_id,
            ATTR_DP: dp,
            ATTR_VALUE: value,
            ATTR_SOURCE: source,
        }
        if self._event_type == EVENT_TYPE_MULTI_PRESS:
            count = guess_press_count(value)
            attributes[ATTR_PRESS_COUNT] = count
            attributes[ATTR_MULTI_PRESS_COUNT] = count

        self._trigger_event(self._event_type, attributes)
        self.async_write_ha_state()


def build_device_info(hass: HomeAssistant, button: dict[str, Any]) -> DeviceInfo:
    """Build the device this button belongs to.

    Since Home Assistant 2026.8 a device belongs to exactly one config entry, so
    we cannot put our entities onto the LocalTuya device — repeating its
    identifiers would fork an unnamed duplicate. We therefore own a device per
    physical switch, keyed on the Tuya device id, and express the relationship
    with ``via_device_id`` so the frontend shows it as connected to the
    LocalTuya device. The Tuya device id is also exposed as ``serial_number``,
    which the frontend renders on the device page.

    The name is taken from the LocalTuya device whenever it can still be found,
    which keeps the two in sync if the user renames it. It is never left empty:
    an unnamed device shows up as "Unnamed device" and robs the entity ids of
    their prefix.
    """
    device_id = str(button.get(CONF_DEVICE_ID) or "")
    name = str(button.get(CONF_DEVICE_NAME) or "").strip()

    source = _source_device(hass, button)
    if source is not None:
        name = source.name_by_user or source.name or name

    if not name:
        name = f"Tuya {device_id}" if device_id else "LocalTuya Buttons"

    # Collected first, because a DeviceInfo cannot be changed like a dict any more.
    fields: dict[str, Any] = {
        "identifiers": {(DOMAIN, device_id or "unassigned")},
        "name": name,
        "manufacturer": "Tuya",
        "model": "Buttons",
    }
    if device_id:
        # Shown on the device page, which saves digging through entity
        # attributes when writing automations or filing a bug report.
        fields["serial_number"] = device_id
    if source is not None:
        # Deliberately via_device_id, not via_device: identifiers are only
        # unique per config entry since 2026.8, so an identifier pair no longer
        # points at a single device.
        # A child device cannot be linked to, its parent can.
        fields["via_device_id"] = getattr(source, "parent_device_id", None) or source.id

    return DeviceInfo(**fields)


def _source_device(
    hass: HomeAssistant, button: dict[str, Any]
) -> dr.DeviceEntry | None:
    """Look up the LocalTuya device this button came from, if it still exists."""
    registry_id = str(button.get(CONF_REGISTRY_ID) or "")
    if registry_id and (device := dr.async_get(hass).async_get(registry_id)):
        return device
    # A device removed from LocalTuya and added again has another registry id.
    tuya_id = str(button.get(CONF_DEVICE_ID) or "")
    return find_localtuya_device(hass, tuya_id) if tuya_id else None


# Kept importable for the test-suite and for readability of the event payloads.
__all__ = [
    "EVENT_TYPE_PRESS",
    "LocalTuyaButtonEvent",
    "async_setup_entry",
]
