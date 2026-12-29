"""Helpers shared by the LocalTuya Buttons integration."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from homeassistant.components.event import ButtonEventType

# Different LocalTuya forks name the fields in their trigger events slightly
# differently. Rather than hard-coding one fork's layout we probe a handful of
# plausible keys, in order of preference.
_DEVICE_ID_KEYS = ("device_id", "dev_id", "device", "id")
_DP_KEYS = ("dp", "dp_id", "dpid", "datapoint", "index")
_VALUE_KEYS = ("value", "dp_value", "new_value", "state")

_SCALAR = (str, int, float, bool)

# Tuya buttons report one event per interaction, with no separate press and
# release, so only the "_end" event types apply.
EVENT_TYPE_PRESS: str = str(ButtonEventType.PRESS_END)
EVENT_TYPE_LONG_PRESS: str = str(ButtonEventType.LONG_PRESS_END)
EVENT_TYPE_MULTI_PRESS: str = str(ButtonEventType.MULTI_PRESS_END)

SUPPORTED_EVENT_TYPES: list[str] = [
    EVENT_TYPE_PRESS,
    EVENT_TYPE_LONG_PRESS,
    EVENT_TYPE_MULTI_PRESS,
]

_LONG_PRESS_HINTS = ("long", "hold", "held")
_MULTI_PRESS_HINTS = ("double", "triple", "quadruple", "multi")
_COUNT_WORDS = {"double": 2, "triple": 3, "quadruple": 4}


def _first_scalar(data: Mapping[str, Any], keys: tuple[str, ...]) -> Any | None:
    """Return the first key from ``keys`` holding a scalar value."""
    for key in keys:
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, _SCALAR):
            return value
    return None


def normalize_event(data: Mapping[str, Any]) -> tuple[str, str, str] | None:
    """Normalize a LocalTuya trigger event payload.

    Returns ``(device_id, dp, value)`` as strings, or ``None`` if the payload
    does not look like a single-datapoint trigger.
    """
    if not isinstance(data, Mapping):
        return None

    dp = _first_scalar(data, _DP_KEYS)
    if dp is None or isinstance(dp, bool):
        return None

    value = _first_scalar(data, _VALUE_KEYS)
    if value is None:
        return None

    device_id = _first_scalar(data, _DEVICE_ID_KEYS)

    return (
        "" if device_id is None else str(device_id),
        str(dp),
        str(value),
    )


def signal_key(dp: Any, value: Any) -> str:
    """Build a stable key identifying a (datapoint, value) pair.

    An event carries a real boolean, which becomes "True", but people type "true".
    """
    if str(value).lower() in ("true", "false"):
        value = str(value).lower()
    return f"{dp}␟{value}"


def signal_id(device_id: Any, dp: Any, value: Any) -> str:
    """Build a stable key identifying a (device, datapoint, value) triple."""
    return f"{device_id}␟{dp}␟{value}"


def rejection_key(device_id: Any, dp: Any, value: Any) -> str:
    """Build the key under which learn mode remembers a rejected signal.

    A sensor reports another number every time, so all numbers of its datapoint
    are rejected at once. Gestures of one button stay distinguishable.
    """
    try:
        float(value)
    except ValueError:
        return signal_id(device_id, dp, value)
    return signal_id(device_id, dp, "number")


def guess_event_type(value: Any) -> str:
    """Guess the standard button event type from the datapoint value.

    Tuya values are wonderfully inconsistent — ``single_click``, ``press_hold``,
    ``double_press``, ``scene`` — so this is only a starting point which the
    user can override.
    """
    text = str(value).lower()
    if any(hint in text for hint in _LONG_PRESS_HINTS):
        return EVENT_TYPE_LONG_PRESS
    if any(hint in text for hint in _MULTI_PRESS_HINTS):
        return EVENT_TYPE_MULTI_PRESS
    return EVENT_TYPE_PRESS


def guess_press_count(value: Any) -> int:
    """Guess how many presses a multi-press value describes."""
    text = str(value).lower()
    for word, count in _COUNT_WORDS.items():
        if word in text:
            return count
    match = re.search(r"(\d+)", text)
    if match:
        number = int(match.group(1))
        if 2 <= number <= 10:
            return number
    return 2
