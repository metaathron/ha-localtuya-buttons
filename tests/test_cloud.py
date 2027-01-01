"""Tests for presses received through the Tuya cloud."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    MockModule,
    async_capture_events,
    mock_integration,
)

from custom_components.localtuya_buttons import cloud as cloud_module
from custom_components.localtuya_buttons import hub as hub_module
from custom_components.localtuya_buttons.const import (
    CONF_BUTTONS,
    CONF_CLOUD,
    CONF_DUPLICATE_WINDOW,
    CONF_EVENT_TYPE,
    CONF_VALUE,
    DOMAIN,
)
from custom_components.localtuya_buttons.util import EVENT_TYPE_LONG_PRESS

from .conftest import TUYA_ID, button, press, setup_entry

DINNER = "event.kitchen_switch_dinner"
MOVIE = "event.kitchen_switch_movie"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A clock of the hub that moves only when told to."""
    start = time.time() - 1000
    now = SimpleNamespace(value=1000.0)
    # The time of a press as the cloud sends it.
    now.stamp = lambda: int((start + now.value) * 1000)
    monkeypatch.setattr(
        hub_module,
        "time",
        SimpleNamespace(monotonic=lambda: now.value, time=lambda: start + now.value),
    )
    # Old reports are recognised by the same clock.
    monkeypatch.setattr(
        cloud_module, "time", SimpleNamespace(time=lambda: start + now.value)
    )
    return now


@pytest.fixture
def cloud(hass: HomeAssistant) -> SimpleNamespace:
    """The switch as the Tuya integration knows it."""
    device = SimpleNamespace(
        local_strategy={
            1: {"status_code": "scene_1"},
            2: {"status_code": "scene_2"},
            3: {"status_code": "switch_mode1"},
        },
        status={"scene_1": "scene", "scene_2": "scene", "switch_mode1": "click"},
    )
    mock_integration(hass, MockModule("tuya"))
    entry = MockConfigEntry(domain="tuya", state=ConfigEntryState.LOADED)
    entry.runtime_data = SimpleNamespace(
        manager=SimpleNamespace(device_map={TUYA_ID: device})
    )
    entry.add_to_hass(hass)
    return device


@pytest.fixture
def two_buttons() -> MockConfigEntry:
    """An entry with two buttons of one switch."""
    return MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={
            CONF_BUTTONS: [button("b1", "Dinner", "1"), button("b2", "Movie", "2")]
        },
    )


async def cloud_press(
    hass: HomeAssistant, *codes: str, age: float = 0, stamp: int | None = None
) -> None:
    """Announce an update of the switch like the Tuya integration does."""
    stamp = stamp or int((time.time() - age) * 1000)
    async_dispatcher_send(
        hass,
        f"tuya_entry_update_{TUYA_ID}",
        list(codes),
        dict.fromkeys(codes, stamp),
    )
    await hass.async_block_till_done()


def presses(events: list[Event], name: str = "dinner") -> list[Any]:
    """Return the sources of the presses of one button."""
    return [
        event.data["new_state"].attributes["source"]
        for event in events
        if event.data["entity_id"].endswith(f"switch_{name}")
        and (state := event.data["new_state"])
        and "source" in state.attributes
        and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
    ]


async def test_first_press_is_used_at_once(
    hass: HomeAssistant,
    cloud: SimpleNamespace,
    clock: SimpleNamespace,
    two_buttons: MockConfigEntry,
) -> None:
    """The copy from the other source is ignored, whichever comes first."""
    await setup_entry(hass, two_buttons)
    events = async_capture_events(hass, "state_changed")
    await press(hass, "1", "scene", TUYA_ID)
    assert presses(events) == ["local"]
    clock.value += 0.4
    await cloud_press(hass, "scene_1", stamp=clock.stamp())
    assert presses(events) == ["local"]

    clock.value += 30
    await cloud_press(hass, "scene_1", stamp=clock.stamp())
    assert presses(events) == ["local", "cloud"]
    clock.value += 0.9
    await press(hass, "1", "scene", TUYA_ID)
    assert presses(events) == ["local", "cloud"]
    assert presses(events, "movie") == []


async def test_quick_presses_all_count(
    hass: HomeAssistant,
    cloud: SimpleNamespace,
    clock: SimpleNamespace,
    entry: MockConfigEntry,
) -> None:
    """Only copies from the other source are ignored."""
    await setup_entry(hass, entry)
    events = async_capture_events(hass, "state_changed")
    await press(hass, "1", "scene", TUYA_ID)
    clock.value += 0.4
    await cloud_press(hass, "scene_1", stamp=clock.stamp())
    clock.value += 0.2
    await press(hass, "1", "scene", TUYA_ID)
    clock.value += 0.4
    await cloud_press(hass, "scene_1", stamp=clock.stamp())
    assert presses(events) == ["local", "local"]


@pytest.mark.parametrize("known", [True, False])
async def test_both_cloud_integrations_announce_a_press(
    hass: HomeAssistant,
    cloud: SimpleNamespace,
    clock: SimpleNamespace,
    entry: MockConfigEntry,
    known: bool,
) -> None:
    """One press fires once, and the next one fires again."""
    await setup_entry(hass, entry)
    events = async_capture_events(hass, "state_changed")
    for _ in range(2):
        stamps = {"scene_1": clock.stamp()} if known else None
        for _ in range(2):
            async_dispatcher_send(
                hass, f"tuya_entry_update_{TUYA_ID}", ["scene_1"], stamps
            )
            await hass.async_block_till_done()
            clock.value += 0.01
        clock.value += 0.5
    assert presses(events) == ["cloud", "cloud"]


async def test_window_can_be_changed(
    hass: HomeAssistant,
    cloud: SimpleNamespace,
    clock: SimpleNamespace,
    entry: MockConfigEntry,
) -> None:
    """A slow cloud needs a longer time."""
    for window, expected in ((1.0, ["local", "cloud"]), (3.0, ["local"])):
        entry = MockConfigEntry(
            domain=DOMAIN,
            version=3,
            options={**entry.options, CONF_DUPLICATE_WINDOW: window},
        )
        await setup_entry(hass, entry)
        events = async_capture_events(hass, "state_changed")
        await press(hass, "1", "scene", TUYA_ID)
        clock.value += 2
        await cloud_press(hass, "scene_1", stamp=clock.stamp())
        assert presses(events) == expected
        assert await hass.config_entries.async_remove(entry.entry_id)


async def test_cloud_can_be_turned_off(
    hass: HomeAssistant, cloud: SimpleNamespace, entry: MockConfigEntry
) -> None:
    """Only LocalTuya is listened to then."""
    entry = MockConfigEntry(
        domain=DOMAIN, version=3, options={**entry.options, CONF_CLOUD: False}
    )
    await setup_entry(hass, entry)
    await cloud_press(hass, "scene_1")
    assert hass.states.get(DINNER).state == STATE_UNKNOWN
    await press(hass, "1", "scene", TUYA_ID)
    assert hass.states.get(DINNER).attributes["source"] == "local"


async def test_pairing_by_name(
    hass: HomeAssistant, cloud: SimpleNamespace, two_buttons: MockConfigEntry
) -> None:
    """The number in the name is used when the cloud does not know the datapoint."""
    cloud.local_strategy = {}
    await setup_entry(hass, two_buttons)
    events = async_capture_events(hass, "state_changed")
    await cloud_press(hass, "scene_2")
    assert presses(events) == []
    assert presses(events, "movie") == ["cloud"]


async def test_updates_that_are_not_presses(
    hass: HomeAssistant, cloud: SimpleNamespace, two_buttons: MockConfigEntry
) -> None:
    """A device that comes back online does not press its buttons."""
    await setup_entry(hass, two_buttons)
    await cloud_press(hass, "scene_1", "scene_2")
    await cloud_press(hass, "scene_1", age=60)
    await cloud_press(hass, "switch_1")
    async_dispatcher_send(hass, f"tuya_entry_update_{TUYA_ID}", None, None)
    await hass.async_block_till_done()
    assert hass.states.get(DINNER).state == STATE_UNKNOWN
    assert hass.states.get(MOVIE).state == STATE_UNKNOWN


async def test_gestures_have_other_names_in_the_cloud(
    hass: HomeAssistant, cloud: SimpleNamespace
) -> None:
    """single_click is click and long_press is press in the cloud."""
    long_press = {CONF_VALUE: "long_press", CONF_EVENT_TYPE: EVENT_TYPE_LONG_PRESS}
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        options={
            CONF_BUTTONS: [
                button("b1", "Dinner", "3", **{CONF_VALUE: "single_click"}),
                button("b2", "Movie", "3", **long_press),
            ]
        },
    )
    await setup_entry(hass, entry)
    events = async_capture_events(hass, "state_changed")
    await cloud_press(hass, "switch_mode1")
    cloud.status["switch_mode1"] = "press"
    await cloud_press(hass, "switch_mode1", stamp=int(time.time() * 1000) + 1)
    assert presses(events) == ["cloud"]
    assert presses(events, "movie") == ["cloud"]


async def test_no_cloud_integration(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Without the device in the cloud the signal means nothing."""
    await setup_entry(hass, entry)
    await cloud_press(hass, "scene_1")
    assert hass.states.get(DINNER).state == STATE_UNKNOWN


async def test_nothing_listens_after_unload(
    hass: HomeAssistant, cloud: SimpleNamespace, entry: MockConfigEntry
) -> None:
    """An unloaded entry ignores the cloud."""
    await setup_entry(hass, entry)
    events = async_capture_events(hass, "state_changed")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await cloud_press(hass, "scene_1")
    assert presses(events) == []


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        # The copy of the first press must not swallow the second one.
        ([(0, "cloud", 0), (0.3, "local", 0), (0.8, "local", 0.8)], 2),
        (
            [
                (0, "cloud", 0),
                (0.3, "local", 0),
                (0.8, "local", 0.8),
                (1, "cloud", 0.8),
            ],
            2,
        ),
        # Both copies come late, the second one after more than a second.
        (
            [
                (0, "local", 0),
                (0.4, "local", 0.4),
                (0.9, "cloud", 0),
                (1.6, "cloud", 0.4),
            ],
            2,
        ),
        ([(0, "local", 0), (6, "cloud", 0.1)], 1),
        # A press which only the cloud knows about.
        ([(0, "local", 0), (0.4, "cloud", 0), (0.9, "cloud", 0.9)], 2),
        ([(0, "local", 0), (5, "cloud", 5)], 2),
    ],
)
async def test_every_press_has_one_copy(
    hass: HomeAssistant,
    cloud: SimpleNamespace,
    clock: SimpleNamespace,
    entry: MockConfigEntry,
    order: list[tuple[float, str, float]],
    expected: int,
) -> None:
    """Quick presses are neither lost nor used twice, even with a slow cloud."""
    await setup_entry(hass, entry)
    events = async_capture_events(hass, "state_changed")
    start = clock.stamp()
    for arrived, source, pressed in order:
        clock.value = 1000 + arrived
        if source == "local":
            await press(hass, "1", "scene", TUYA_ID)
        else:
            await cloud_press(hass, "scene_1", stamp=start + int(pressed * 1000))
    assert len(presses(events)) == expected
