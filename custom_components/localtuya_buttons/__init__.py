"""The LocalTuya Buttons integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_BUTTONS,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_EVENT_TYPE,
    CONF_ID,
    CONF_IDENTIFIERS,
    CONF_REGISTRY_ID,
    CONF_VALUE,
    DOMAIN,
)
from .hub import ButtonHub
from .util import guess_event_type

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.EVENT]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up LocalTuya Buttons from a config entry."""
    _async_purge_removed_buttons(hass, entry)

    hub = ButtonHub(hass, entry)
    hub.async_start()
    entry.runtime_data = hub

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hub: ButtonHub | None = getattr(entry, "runtime_data", None)
        if hub is not None:
            hub.async_stop()
    return unload_ok


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an old config entry.

    Version 1 stored the device on the config entry, so one entry meant one
    LocalTuya device. Version 2 moved the device onto each button. Version 3
    replaced the copied device identifiers with a device registry id, because
    Home Assistant 2026.8 made identifiers unique per config entry — repeating
    another integration's identifiers now forks an unnamed duplicate device
    instead of joining the original.
    """
    if entry.version > 3:
        # Downgrades are not supported.
        return False

    data = dict(entry.data)
    options = dict(entry.options)
    buttons = [dict(button) for button in options.get(CONF_BUTTONS, [])]

    if entry.version == 1:
        for button in buttons:
            button.setdefault(CONF_DEVICE_ID, data.get(CONF_DEVICE_ID, ""))
            button.setdefault(CONF_DEVICE_NAME, data.get(CONF_DEVICE_NAME, ""))
            button.setdefault(CONF_IDENTIFIERS, data.get(CONF_IDENTIFIERS, []))
        data = {}

    if entry.version <= 2:
        # Imported here to keep the module import graph of the runtime path free
        # of the config flow.
        from .config_flow import _resolve_device

        for button in buttons:
            button.pop(CONF_IDENTIFIERS, None)
            registry_id, device_name, tuya_id = _resolve_device(
                hass, tuya_id=str(button.get(CONF_DEVICE_ID) or "")
            )
            button[CONF_REGISTRY_ID] = registry_id
            button[CONF_DEVICE_ID] = tuya_id
            button[CONF_DEVICE_NAME] = button.get(CONF_DEVICE_NAME) or device_name
            button.setdefault(
                CONF_EVENT_TYPE, guess_event_type(button.get(CONF_VALUE, ""))
            )

    hass.config_entries.async_update_entry(
        entry,
        data=data,
        options={**options, CONF_BUTTONS: buttons},
        version=3,
    )
    _LOGGER.info("Migrated %d button(s) to config entry version 3", len(buttons))
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a device from the UI once it has no buttons left."""
    tuya_ids = {
        str(button.get(CONF_DEVICE_ID) or "") or "unassigned"
        for button in entry.options.get(CONF_BUTTONS, [])
    }
    return not any(
        domain == DOMAIN and identifier in tuya_ids
        for domain, identifier in device.identifiers
    )


@callback
def _async_purge_removed_buttons(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Drop registry entries for buttons that no longer exist.

    Removing a button only takes it out of the options; without this the entity
    stays behind in the registry and shows up as permanently unavailable. Runs
    on every setup, and the options flow reloads the entry, so a removal in the
    UI cleans up immediately.
    """
    entity_registry = er.async_get(hass)
    known = {
        f"{entry.entry_id}_{button[CONF_ID]}"
        for button in entry.options.get(CONF_BUTTONS, [])
    }

    removed = 0
    for entity in list(
        er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    ):
        if entity.unique_id in known:
            continue
        entity_registry.async_remove(entity.entity_id)
        removed += 1

    if removed:
        _LOGGER.debug("Removed %d orphaned button entity/ies", removed)

    # A device left without entities would linger as an empty card.
    device_registry = dr.async_get(hass)
    for device in list(
        dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    ):
        if er.async_entries_for_device(
            entity_registry, device.id, include_disabled_entities=True
        ):
            continue
        device_registry.async_remove_device(device.id)
        _LOGGER.debug("Removed empty device %s", device.name)


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when the button list changes."""
    await hass.config_entries.async_reload(entry.entry_id)
