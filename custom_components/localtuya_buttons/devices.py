"""Access to the devices of LocalTuya."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import LOCALTUYA_DOMAIN


def localtuya_devices(hass: HomeAssistant) -> list[dr.DeviceEntry]:
    """Return every device registered by a LocalTuya config entry."""
    dev_reg = dr.async_get(hass)
    devices: list[dr.DeviceEntry] = []
    seen: set[str] = set()
    for entry in hass.config_entries.async_entries(LOCALTUYA_DOMAIN):
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            if device.id in seen:
                continue
            seen.add(device.id)
            devices.append(device)
    devices.sort(key=lambda device: (device.name_by_user or device.name or "").lower())
    return devices


def tuya_device_id(device: dr.DeviceEntry) -> str:
    """Best-effort extraction of the Tuya device id from a device entry."""
    for domain, identifier in device.identifiers:
        if domain != LOCALTUYA_DOMAIN:
            continue
        value = str(identifier)
        # LocalTuya forks prefix the identifier differently; strip what we know.
        for prefix in ("local_", "localtuya_"):
            if value.startswith(prefix):
                value = value[len(prefix) :]
                break
        return value
    return ""


def find_localtuya_device(hass: HomeAssistant, tuya_id: str) -> dr.DeviceEntry | None:
    """Find a device by its Tuya device id."""
    return next(
        (
            device
            for device in localtuya_devices(hass)
            if tuya_device_id(device) == tuya_id
        ),
        None,
    )
