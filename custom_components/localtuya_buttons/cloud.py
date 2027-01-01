"""Presses received through the Tuya cloud.

When LocalTuya loses a device, the press often still reaches Home Assistant
through the Tuya integration or Xtend Tuya. Nothing is imported from them, so
neither of them has to be installed.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import re
import time
from typing import Any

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
