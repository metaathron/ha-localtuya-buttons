"""Config and options flow for LocalTuya Buttons, including the learn mode."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from typing import Any
import uuid

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
import voluptuous as vol

from .cloud import find_press, is_button_name, local_value, same_value
from .const import (
    CLOUD_SIGNAL,
    CONF_BUTTONS,
    CONF_CLOUD,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DP,
    CONF_DUPLICATE_WINDOW,
    CONF_EVENT_NAMES,
    CONF_EVENT_TYPE,
    CONF_ID,
    CONF_NAME,
    CONF_REGISTRY_ID,
    CONF_VALUE,
    DEFAULT_DUPLICATE_WINDOW,
    DEFAULT_EVENT_NAMES,
    DOMAIN,
    LEARN_TIMEOUT,
    MAX_DUPLICATE_WINDOW,
)
from .devices import find_localtuya_device, localtuya_devices, tuya_device_id
from .hub import configured_event_names
from .util import (
    SUPPORTED_EVENT_TYPES,
    guess_event_type,
    normalize_event,
    rejection_key,
    signal_key,
)

_LOGGER = logging.getLogger(__name__)

FIELD_NAME = "name"
FIELD_DEVICE = "device"
FIELD_DEVICE_ID = "device_id"
FIELD_DP = "dp"
FIELD_VALUE = "value"
FIELD_BUTTONS = "buttons"
FIELD_EVENT_TYPE = "event_type"
FIELD_RETRY = "retry"

TITLE = "LocalTuya Buttons"


# --- device registry helpers -------------------------------------------------


def _device_label(device: dr.DeviceEntry) -> str:
    return device.name_by_user or device.name or device.id


def _resolve_device(
    hass: HomeAssistant, registry_id: str = "", tuya_id: str = ""
) -> tuple[str, str, str]:
    """Work out which device a button belongs to.

    ``registry_id`` is a Home Assistant device registry id (from the picker),
    ``tuya_id`` a Tuya device id (typed in, or seen in a learned event). Returns
    ``(registry_id, device_name, tuya_id)``. An empty registry id means no
    LocalTuya device was found, and the integration will create one of its own.
    """
    device: dr.DeviceEntry | None = None

    if registry_id:
        device = dr.async_get(hass).async_get(registry_id)

    if device is None and tuya_id:
        device = find_localtuya_device(hass, tuya_id)

    if device is None:
        return "", (f"Tuya {tuya_id}" if tuya_id else TITLE), tuya_id

    return device.id, _device_label(device), (tuya_id or tuya_device_id(device))


def _event_type_selector() -> SelectSelector:
    """Dropdown of the standard button event types."""
    return SelectSelector(
        SelectSelectorConfig(
            options=list(SUPPORTED_EVENT_TYPES),
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="button_event_type",
        )
    )


# --- shared flow steps -------------------------------------------------------


class _ButtonFlowMixin:
    """Learn / manual / remove steps shared by the config and options flows."""

    hass: HomeAssistant
    _buttons: list[dict[str, Any]]
    _rejected: set[str]
    _event_names: list[str] = DEFAULT_EVENT_NAMES
    _detect_task: asyncio.Task | None = None
    _detected: dict[str, str] | None = None
    _has_settings = False

    @property
    def _cloud_enabled(self) -> bool:
        """Whether presses from the cloud can be learned."""
        return True

    # --- helpers -------------------------------------------------------------

    def _is_configured(self, device_id: str, dp: str, value: str) -> bool:
        """Whether this exact signal is already bound to a button."""
        key = signal_key(dp, value)
        for button in self._buttons:
            if signal_key(button[CONF_DP], button[CONF_VALUE]) != key:
                continue
            existing = str(button.get(CONF_DEVICE_ID) or "")
            if not existing or not device_id or existing == device_id:
                return True
        return False

    def _store_button(
        self,
        name: str,
        dp: str,
        value: str,
        event_type: str,
        registry_id: str = "",
        tuya_id: str = "",
    ) -> None:
        """Resolve the device and append a button."""
        resolved_registry_id, device_name, resolved_tuya_id = _resolve_device(
            self.hass, registry_id=registry_id, tuya_id=tuya_id
        )
        self._buttons.append(
            {
                CONF_ID: uuid.uuid4().hex[:8],
                CONF_NAME: name,
                CONF_DP: str(dp),
                CONF_VALUE: str(value),
                CONF_EVENT_TYPE: event_type,
                CONF_DEVICE_ID: resolved_tuya_id,
                CONF_DEVICE_NAME: device_name,
                CONF_REGISTRY_ID: resolved_registry_id,
            }
        )

    # --- menu ----------------------------------------------------------------

    async def async_step_menu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask what to do next."""
        options = ["learn", "manual"]
        if self._buttons:
            options.append("remove")
        if self._has_settings:
            options.append("settings")
        options.append("finish")
        return self.async_show_menu(
            step_id="menu",
            menu_options=options,
            description_placeholders={"configured": str(len(self._buttons))},
        )

    # --- learn mode ----------------------------------------------------------

    async def _async_wait_for_press(self) -> dict[str, str] | None:
        """Block until an unknown button is pressed, or the timeout expires."""
        pressed = asyncio.Event()
        captured: dict[str, str] = {}

        @callback
        def _capture(event: Event) -> None:
            parsed = normalize_event(event.data)
            if parsed is None:
                return
            device_id, dp, value = parsed
            # Without a device id we could not tell this switch from the next
            # one, and the button would fire on every device reporting the same
            # datapoint. Such an event has to be entered by hand instead.
            if not device_id:
                _LOGGER.debug("Ignoring event without a device id: %s", event.data)
                return
            _accept(device_id, dp, value)

        @callback
        def _accept(device_id: str, dp: str, value: str) -> None:
            if captured:
                return
            # Skip signals that are already bound, and ones the user has just
            # rejected — otherwise a chatty sensor would win the race every
            # time and the retry would never get anywhere.
            if self._is_configured(device_id, dp, value):
                return
            if rejection_key(device_id, dp, value) in self._rejected:
                return
            captured.update({CONF_DEVICE_ID: device_id, CONF_DP: dp, CONF_VALUE: value})
            pressed.set()

        unsubs = [
            self.hass.bus.async_listen(name, _capture) for name in self._event_names
        ]
        if self._cloud_enabled:
            unsubs += [
                self._listen_to_cloud(tuya_id, _accept)
                for device in localtuya_devices(self.hass)
                if (tuya_id := tuya_device_id(device))
            ]
        try:
            await asyncio.wait_for(pressed.wait(), timeout=LEARN_TIMEOUT)
        except TimeoutError:
            return None
        finally:
            for unsub in unsubs:
                unsub()

        return captured

    @callback
    def _listen_to_cloud(
        self, device_id: str, accept: Callable[[str, str, str], None]
    ) -> Callable[[], None]:
        """Learn also from the cloud, when LocalTuya has lost the device."""

        @callback
        def _handle(codes: Any = None, timestamps: Any = None) -> None:
            press = find_press(self.hass, device_id, codes, timestamps, is_button_name)
            # The cloud may use another name for the gesture of a known button.
            if press is None or any(
                button.get(CONF_DEVICE_ID) == device_id
                and button[CONF_DP] == press.dp
                and same_value(button[CONF_VALUE], press.value)
                for button in self._buttons
            ):
                return
            accept(device_id, press.dp, local_value(press))

        return async_dispatcher_connect(
            self.hass, f"{CLOUD_SIGNAL}_{device_id}", _handle
        )

    async def async_step_learn(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for the user to press a button, then move on by itself."""
        if self._detect_task is None:
            self._detect_task = self.hass.async_create_task(
                self._async_wait_for_press()
            )

        if not self._detect_task.done():
            return self.async_show_progress(
                step_id="learn",
                progress_action="wait_for_press",
                progress_task=self._detect_task,
                description_placeholders={"timeout": str(LEARN_TIMEOUT)},
            )

        return self.async_show_progress_done(next_step_id="learn_result")

    async def async_step_learn_result(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Route to the naming form, or back if nothing was detected."""
        task, self._detect_task = self._detect_task, None
        detected = task.result() if task is not None else None

        if not detected:
            return await self.async_step_learn_timeout()

        self._detected = detected
        return await self.async_step_name()

    async def async_step_learn_timeout(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Nothing arrived within the timeout."""
        return self.async_show_menu(
            step_id="learn_timeout",
            menu_options=["learn", "manual", "menu"],
        )

    async def async_step_name(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name the button that was just learned.

        The form spells out exactly which signal was caught, because LocalTuya
        events are a shared bus — a thermometer reporting a temperature looks
        much like a button press, and without the details there is no way to
        tell that the wrong thing was captured.
        """
        detected = self._detected or {}
        device_id = detected.get(CONF_DEVICE_ID, "")
        dp = detected.get(CONF_DP, "")
        value = detected.get(CONF_VALUE, "")
        _, device_name, _ = _resolve_device(self.hass, tuya_id=device_id)

        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(FIELD_RETRY):
                # Remember the rejection so the same signal cannot win again.
                self._rejected.add(rejection_key(device_id, dp, value))
                self._detected = None
                return await self.async_step_learn()

            name = str(user_input.get(FIELD_NAME) or "").strip()
            if not name:
                errors[FIELD_NAME] = "name_required"
            else:
                self._store_button(
                    name,
                    dp,
                    value,
                    str(user_input.get(FIELD_EVENT_TYPE) or guess_event_type(value)),
                    tuya_id=device_id,
                )
                self._detected = None
                return await self.async_step_menu()

        return self.async_show_form(
            step_id="name",
            data_schema=vol.Schema(
                {
                    vol.Optional(FIELD_NAME, default=""): TextSelector(),
                    vol.Optional(
                        FIELD_EVENT_TYPE, default=guess_event_type(value)
                    ): _event_type_selector(),
                    vol.Optional(FIELD_RETRY, default=False): BooleanSelector(),
                }
            ),
            errors=errors,
            description_placeholders={
                "device": device_name,
                "device_id": device_id or "?",
                "dp": dp,
                "value": value,
            },
        )

    # --- manual entry --------------------------------------------------------

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a button by filling everything in by hand."""
        devices = localtuya_devices(self.hass)
        errors: dict[str, str] = {}

        if user_input is not None:
            name = str(user_input.get(FIELD_NAME) or "").strip()
            registry_id = str(user_input.get(FIELD_DEVICE) or "").strip()
            typed_id = str(user_input.get(FIELD_DEVICE_ID) or "").strip()
            dp = str(user_input.get(FIELD_DP) or "").strip()
            value = str(user_input.get(FIELD_VALUE) or "").strip()
            event_type = str(user_input.get(FIELD_EVENT_TYPE) or "")

            if not name:
                errors[FIELD_NAME] = "name_required"
            elif not registry_id and not typed_id:
                errors[FIELD_DEVICE] = "device_required"
            elif not dp:
                errors[FIELD_DP] = "dp_required"
            else:
                _, _, resolved_id = _resolve_device(
                    self.hass, registry_id=registry_id, tuya_id=typed_id
                )
                if not resolved_id:
                    # The picked device carries no recognisable Tuya id. Without
                    # one the button would react to every device reporting the
                    # same datapoint, so we insist on it.
                    errors[FIELD_DEVICE_ID] = "device_id_required"
                elif self._is_configured(resolved_id, dp, value):
                    errors[FIELD_DP] = "duplicate_button"
                else:
                    self._store_button(
                        name,
                        dp,
                        value,
                        event_type or guess_event_type(value),
                        registry_id=registry_id,
                        tuya_id=typed_id,
                    )
                    return await self.async_step_menu()

        device_options = [
            SelectOptionDict(value=device.id, label=_device_label(device))
            for device in devices
        ]

        fields: dict[Any, Any] = {vol.Required(FIELD_NAME, default=""): TextSelector()}
        if device_options:
            fields[vol.Optional(FIELD_DEVICE)] = SelectSelector(
                SelectSelectorConfig(
                    options=device_options, mode=SelectSelectorMode.DROPDOWN
                )
            )
        fields[vol.Optional(FIELD_DEVICE_ID, default="")] = TextSelector()
        fields[vol.Required(FIELD_DP, default="")] = TextSelector()
        fields[vol.Required(FIELD_VALUE, default="scene")] = TextSelector()
        fields[vol.Optional(FIELD_EVENT_TYPE)] = _event_type_selector()

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={"count": str(len(devices))},
        )

    # --- removal and completion ---------------------------------------------

    async def async_step_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more configured buttons."""
        if user_input is not None:
            doomed = set(user_input.get(FIELD_BUTTONS) or [])
            self._buttons = [
                button for button in self._buttons if button[CONF_ID] not in doomed
            ]
            return await self.async_step_menu()

        options = [
            SelectOptionDict(
                value=button[CONF_ID],
                label=(
                    f"{button.get(CONF_DEVICE_NAME) or '?'} — {button[CONF_NAME]}"
                    f"  (DP {button[CONF_DP]} → {button[CONF_VALUE]})"
                ),
            )
            for button in self._buttons
        ]
        return self.async_show_form(
            step_id="remove",
            data_schema=vol.Schema(
                {
                    vol.Optional(FIELD_BUTTONS, default=[]): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Persist the configuration."""
        return await self._async_finish()

    async def _async_finish(self) -> ConfigFlowResult:
        raise NotImplementedError

    @callback
    def async_remove(self) -> None:
        """Clean up when the flow is discarded."""
        if self._detect_task is not None and not self._detect_task.done():
            self._detect_task.cancel()
        self._detect_task = None


class LocalTuyaButtonsConfigFlow(_ButtonFlowMixin, ConfigFlow, domain=DOMAIN):
    """Initial setup. A single entry holds every button in the installation."""

    VERSION = 3

    def __init__(self) -> None:
        self._buttons = []
        self._rejected = set()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start the flow."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return await self.async_step_menu()

    async def _async_finish(self) -> ConfigFlowResult:
        return self.async_create_entry(
            title=TITLE,
            data={},
            options={
                CONF_BUTTONS: self._buttons,
                CONF_EVENT_NAMES: list(DEFAULT_EVENT_NAMES),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return LocalTuyaButtonsOptionsFlow()


class LocalTuyaButtonsOptionsFlow(_ButtonFlowMixin, OptionsFlow):
    """Add or remove buttons and change the settings after initial setup."""

    _has_settings = True

    @property
    def _cloud_enabled(self) -> bool:
        """Follow the setting, also when it was changed a moment ago."""
        options = {**self.config_entry.options, **self._settings}
        return bool(options.get(CONF_CLOUD, True))

    def __init__(self) -> None:
        self._buttons = []
        self._rejected = set()
        self._settings: dict[str, Any] = {}
        self._loaded = False

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Entry point of the options flow."""
        if not self._loaded:
            self._buttons = [
                dict(button)
                for button in self.config_entry.options.get(CONF_BUTTONS, [])
            ]
            self._event_names = configured_event_names(self.config_entry)
            self._loaded = True
        return await self.async_step_menu()

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how presses from the Tuya cloud are handled."""
        if user_input is not None:
            self._settings = user_input
            return await self.async_step_menu()

        current = {**self.config_entry.options, **self._settings}
        return self.async_show_form(
            step_id="settings",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CLOUD, default=current.get(CONF_CLOUD, True)
                    ): BooleanSelector(),
                    vol.Required(
                        CONF_DUPLICATE_WINDOW,
                        default=current.get(
                            CONF_DUPLICATE_WINDOW, DEFAULT_DUPLICATE_WINDOW
                        ),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0.1,
                            max=MAX_DUPLICATE_WINDOW,
                            step=0.1,
                            unit_of_measurement="s",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
        )

    async def _async_finish(self) -> ConfigFlowResult:
        return self.async_create_entry(
            title="",
            data={
                **self.config_entry.options,
                **self._settings,
                CONF_BUTTONS: self._buttons,
            },
        )
