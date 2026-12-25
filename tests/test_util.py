"""Tests for the helpers that interpret LocalTuya events."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.localtuya_buttons.util import (
    EVENT_TYPE_LONG_PRESS,
    EVENT_TYPE_MULTI_PRESS,
    EVENT_TYPE_PRESS,
    guess_event_type,
    guess_press_count,
    normalize_event,
)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"device_id": "a", "dp": "1", "value": "scene"}, ("a", "1", "scene")),
        ({"dev_id": "a", "dp_id": 1, "new_value": True}, ("a", "1", "True")),
        ({"dp": 1, "value": "scene"}, ("", "1", "scene")),
        ({"device_id": "a", "value": "scene"}, None),
        ({"device_id": "a", "dp": "1"}, None),
        ({"device_id": "a", "dp": True, "value": "scene"}, None),
        ({"device_id": "a", "dp": "1", "value": {"x": 1}}, None),
        ({"device_id": "a", "states": {"1": "scene"}}, None),
    ],
)
def test_normalize_event(
    data: dict[str, Any], expected: tuple[str, str, str] | None
) -> None:
    """The layouts of all forks are understood, anything else is ignored."""
    assert normalize_event(data) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("scene", EVENT_TYPE_PRESS),
        ("single_click", EVENT_TYPE_PRESS),
        ("press_hold", EVENT_TYPE_LONG_PRESS),
        ("long_press", EVENT_TYPE_LONG_PRESS),
        ("double_click", EVENT_TYPE_MULTI_PRESS),
    ],
)
def test_guess_event_type(value: str, expected: str) -> None:
    """The gesture is guessed from the value."""
    assert guess_event_type(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("double_click", 2), ("triple", 3), ("multi_4", 4), ("multi_99", 2), ("multi", 2)],
)
def test_guess_press_count(value: str, expected: int) -> None:
    """The number of presses is guessed from the value."""
    assert guess_press_count(value) == expected
