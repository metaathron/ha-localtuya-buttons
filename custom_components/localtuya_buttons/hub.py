"""Event bus plumbing for the LocalTuya Buttons integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .cloud import cloud_devices, datapoint_of_code, is_recent, same_value
from .const import (
    CLOUD_MAX_AGE,
    CLOUD_REPEAT,
    CLOUD_SIGNAL,
    CONF_CLOUD,
    CONF_DUPLICATE_WINDOW,
    CONF_EVENT_NAMES,
    DEFAULT_DUPLICATE_WINDOW,
    DEFAULT_EVENT_NAMES,
    SOURCE_CLOUD,
    SOURCE_LOCAL,
)
from .util import normalize_event, signal_key

_LOGGER = logging.getLogger(__name__)

PressCallback = Callable[[str, str, str, str], None]


def configured_event_names(entry: ConfigEntry) -> list[str]:
    """Return the names of the events LocalTuya fires."""
    configured = entry.options.get(CONF_EVENT_NAMES)
    if isinstance(configured, list) and configured:
        return [str(name) for name in configured]
    return list(DEFAULT_EVENT_NAMES)


@dataclass(slots=True)
class _Press:
    """A used press, whose copy from the other source has not arrived yet."""

    source: str
    # When it arrived, on the clock that never jumps.
    arrived: float
    # When the button was pressed, if the source says so.
    pressed: float


@dataclass(slots=True)
class _Subscription:
    """One entity waiting for one (device, datapoint, value) combination."""

    device_id: str
    dp: str
    value: str
    press_callback: PressCallback
    unpaired: list[_Press] = field(default_factory=list)
    last_cloud: float = float("-inf")
    last_stamp: Any = None

    @callback
    def press(
        self, value: str, source: str, window: float, timestamp: Any = None
    ) -> None:
        """Use a press, unless it is a copy of one from the other source.

        Every press has at most one copy, so quick presses in a row all count,
        whichever source is faster. A copy arrives soon after the press. When the
        cloud is slow, the time of the press it sends tells them apart.
        """
        now = time.monotonic()
        pressed = (
            timestamp / 1000 if isinstance(timestamp, (int, float)) else time.time()
        )
        limit = max(window, CLOUD_MAX_AGE)
        self.unpaired = [item for item in self.unpaired if now - item.arrived <= limit]
        for item in self.unpaired:
            if item.source != source and (
                now - item.arrived <= window or abs(pressed - item.pressed) <= window
            ):
                _LOGGER.debug("Press from %s is a copy, ignoring it", source)
                self.unpaired.remove(item)
                return
        self.unpaired.append(_Press(source, now, pressed))
        self.press_callback(self.device_id, self.dp, value, source)

    @callback
    def is_announced_again(self, timestamp: Any) -> bool:
        """Whether this cloud press was already announced.

        The Tuya integration and Xtend Tuya announce the same press, each on its
        own. The second one comes almost immediately, or carries the same time.
        """
        now = time.monotonic()
        again = now - self.last_cloud < CLOUD_REPEAT or (
            timestamp is not None and timestamp == self.last_stamp
        )
        if not again:
            self.last_cloud = now
            self.last_stamp = timestamp
        return again

    def matches(self, device_id: str) -> bool:
        """Whether an event from ``device_id`` belongs to this subscription.

        The device id is what tells two identical switches apart — they will
        happily report the same datapoint and value — so the match is exact.
        Treating a missing id as a wildcard would make one button fire for every
        switch in the installation.
        """
        return bool(device_id) and self.device_id == device_id


class ButtonHub:
    """Fans LocalTuya trigger events out to the button entities.

    A single set of listeners is registered per config entry, no matter how many
    buttons or devices it covers. Presses also come through the Tuya cloud, if one
    of its integrations is installed. Whichever comes first is used.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._unsubs: list[Callable[[], None]] = []
        self._subscriptions: dict[str, list[_Subscription]] = {}
        self._cloud_unsubs: dict[str, Callable[[], None]] = {}
        self._cloud_enabled = bool(entry.options.get(CONF_CLOUD, True))
        self._duplicate_window = float(
            entry.options.get(CONF_DUPLICATE_WINDOW, DEFAULT_DUPLICATE_WINDOW)
        )

    @property
    def event_names(self) -> list[str]:
        """Event names to listen on."""
        return configured_event_names(self.entry)

    @callback
    def async_start(self) -> None:
        """Subscribe to the event bus."""
        if self._unsubs:
            return
        for name in self.event_names:
            self._unsubs.append(self.hass.bus.async_listen(name, self._async_handle))

    @callback
    def async_stop(self) -> None:
        """Unsubscribe from the event bus."""
        while self._unsubs:
            self._unsubs.pop()()
        for unsub in self._cloud_unsubs.values():
            unsub()
        self._cloud_unsubs.clear()
        self._subscriptions.clear()

    @callback
    def async_register(
        self, device_id: str, dp: str, value: str, press_callback: PressCallback
    ) -> Callable[[], None]:
        """Register a callback for one (device, datapoint, value) combination."""
        key = signal_key(dp, value)
        subscription = _Subscription(
            str(device_id or ""), str(dp), str(value), press_callback
        )
        self._subscriptions.setdefault(key, []).append(subscription)
        self._listen_to_cloud(subscription.device_id)

        @callback
        def _unregister() -> None:
            subscriptions = self._subscriptions.get(key)
            if not subscriptions:
                return
            if subscription in subscriptions:
                subscriptions.remove(subscription)
            if not subscriptions:
                self._subscriptions.pop(key, None)

        return _unregister

    @callback
    def _async_handle(self, event: Event) -> None:
        """Handle one LocalTuya trigger event."""
        parsed = normalize_event(event.data)
        if parsed is None:
            return
        device_id, dp, value = parsed

        subscriptions = [
            subscription
            for subscription in self._subscriptions.get(signal_key(dp, value), ())
            if subscription.matches(device_id)
        ]
        if not subscriptions:
            return

        _LOGGER.debug(
            "Button press: device=%s dp=%s value=%s (%d entity/ies)",
            device_id,
            dp,
            value,
            len(subscriptions),
        )
        for subscription in subscriptions:
            subscription.press(value, SOURCE_LOCAL, self._duplicate_window)

    @callback
    def _listen_to_cloud(self, device_id: str) -> None:
        """Listen to the updates of a device that come through the cloud."""
        if not self._cloud_enabled or not device_id or device_id in self._cloud_unsubs:
            return

        @callback
        def _handle(codes: Any = None, timestamps: Any = None) -> None:
            self._async_handle_cloud(device_id, codes, timestamps)

        self._cloud_unsubs[device_id] = async_dispatcher_connect(
            self.hass, f"{CLOUD_SIGNAL}_{device_id}", _handle
        )

    @callback
    def _async_handle_cloud(self, device_id: str, codes: Any, timestamps: Any) -> None:
        """Handle one update of a device received through the cloud."""
        # An update without the list of changes is not a press.
        if not codes:
            return
        subscriptions = [
            subscription
            for group in self._subscriptions.values()
            for subscription in group
            if subscription.matches(device_id)
        ]
        for device in cloud_devices(self.hass, device_id):
            known = {subscription.dp for subscription in subscriptions}
            pressed = {
                dp: code
                for code in codes
                if (dp := datapoint_of_code(device, code)) in known
            }
            if pressed:
                break
        else:
            return
        # A device that comes back online reports all its buttons at once.
        if len(pressed) != 1:
            return
        ((dp, code),) = pressed.items()
        timestamp = (timestamps or {}).get(code)
        if not is_recent(timestamp):
            return

        value = device.status.get(code)
        for subscription in subscriptions:
            if subscription.dp != dp or not same_value(subscription.value, value):
                continue
            if subscription.is_announced_again(timestamp):
                continue
            subscription.press(
                subscription.value, SOURCE_CLOUD, self._duplicate_window, timestamp
            )
