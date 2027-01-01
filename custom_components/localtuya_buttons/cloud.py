"""Presses received through the Tuya cloud.

When LocalTuya loses a device, the press often still reaches Home Assistant
through the Tuya integration or Xtend Tuya. Nothing is imported from them, so
neither of them has to be installed.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import re
import time
from typing import Any, NamedTuple

from homeassistant.core import HomeAssistant

from .const import CLOUD_DOMAINS, CLOUD_MAX_AGE

# The cloud translates some values. Only the gestures are listed here, other
# values are the same on both sides.
_GESTURES = {
    "single_click": "click",
    "single_press": "click",
    "double_press": "double_click",
    "long_press": "press",
    "press_hold": "press",
}

# Names like scene_4 or switch_mode1.
_BUTTON_CODE = re.compile(r"(?:scene_|switch_mode|switch_type_)(\d+)")


class CloudPress(NamedTuple):
    """A press of a button as the cloud describes it."""

    dp: str
    code: str
    value: Any
    timestamp: Any
    device: Any


def same_value(local: Any, cloud: Any) -> bool:
    """Whether the cloud value describes the same gesture as the local one."""
    values = [str(value).lower() for value in (local, cloud)]
    first, second = (_GESTURES.get(value, value) for value in values)
    return first == second


def cloud_devices(hass: HomeAssistant, device_id: str) -> Iterator[Any]:
    """Return the device as the loaded cloud integrations know it."""
    for domain in CLOUD_DOMAINS:
        for entry in hass.config_entries.async_loaded_entries(domain):
            manager = getattr(getattr(entry, "runtime_data", None), "manager", None)
            devices = getattr(manager, "device_map", None)
            if isinstance(devices, Mapping) and (device := devices.get(device_id)):
                yield device


def datapoint_of_code(device: Any, code: str) -> str | None:
    """Return the datapoint number behind a name used by the cloud.

    The cloud integration usually knows it. Otherwise the number of the button in
    the name is used, which is the datapoint number of scene switches.
    """
    strategy = getattr(device, "local_strategy", None)
    if isinstance(strategy, Mapping):
        for number, item in strategy.items():
            if isinstance(item, Mapping) and item.get("status_code") == code:
                return str(number)
    match = _BUTTON_CODE.fullmatch(code)
    return match.group(1) if match else None


def is_recent(timestamp: Any) -> bool:
    """Whether a report is new. Not every report says when it was created."""
    if not isinstance(timestamp, (int, float)):
        return True
    return abs(time.time() - timestamp / 1000) <= CLOUD_MAX_AGE


def find_press(
    hass: HomeAssistant,
    device_id: str,
    codes: Any,
    timestamps: Any,
    is_button: Callable[[str, str], bool],
) -> CloudPress | None:
    """Find the press in an update of a device received through the cloud.

    ``is_button`` tells from the datapoint and its name in the cloud whether it is
    a button of interest.
    """
    # An update without the list of changes is not a press.
    if not codes:
        return None
    for device in cloud_devices(hass, device_id):
        pressed = {
            dp: code
            for code in codes
            if (dp := datapoint_of_code(device, code)) and is_button(dp, code)
        }
        if pressed:
            break
    else:
        return None
    # A device that comes back online reports all its buttons at once.
    if len(pressed) != 1:
        return None
    ((dp, code),) = pressed.items()
    timestamp = (timestamps or {}).get(code)
    if not is_recent(timestamp):
        return None
    return CloudPress(dp, code, device.status.get(code), timestamp, device)


def is_button_name(dp: str, code: str) -> bool:
    """Whether the cloud calls the datapoint a button."""
    return bool(_BUTTON_CODE.fullmatch(code))


def local_value(press: CloudPress) -> str:
    """Return the value LocalTuya reports for the same press.

    The cloud integration knows how the cloud translates the values.
    """
    strategy = getattr(press.device, "local_strategy", None)
    items = strategy.items() if isinstance(strategy, Mapping) else ()
    for number, item in items:
        if str(number) != press.dp or not isinstance(item, Mapping):
            continue
        mapping = (item.get("config_item") or {}).get("enumMappingMap") or {}
        for local, cloud in mapping.items():
            if isinstance(cloud, Mapping) and cloud.get("value") == press.value:
                return str(local)
    return str(press.value)
