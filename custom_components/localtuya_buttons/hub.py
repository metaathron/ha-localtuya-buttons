"""Event bus plumbing for the LocalTuya Buttons integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback

from .const import CONF_EVENT_NAMES, DEFAULT_EVENT_NAMES
from .util import normalize_event, signal_key

_LOGGER = logging.getLogger(__name__)

PressCallback = Callable[[str, str, str], None]


def configured_event_names(entry: ConfigEntry) -> list[str]:
    """Return the names of the events LocalTuya fires."""
    configured = entry.options.get(CONF_EVENT_NAMES)
    if isinstance(configured, list) and configured:
        return [str(name) for name in configured]
    return list(DEFAULT_EVENT_NAMES)


@dataclass(slots=True)
class _Subscription:
    """One entity waiting for one (device, datapoint, value) combination."""

    device_id: str
    press_callback: PressCallback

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
    buttons or devices it covers.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._unsubs: list[Callable[[], None]] = []
        self._subscriptions: dict[str, list[_Subscription]] = {}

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
        self._subscriptions.clear()

    @callback
    def async_register(
        self, device_id: str, dp: str, value: str, press_callback: PressCallback
    ) -> Callable[[], None]:
        """Register a callback for one (device, datapoint, value) combination."""
        key = signal_key(dp, value)
        subscription = _Subscription(str(device_id or ""), press_callback)
        self._subscriptions.setdefault(key, []).append(subscription)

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
            subscription.press_callback(device_id, dp, value)
