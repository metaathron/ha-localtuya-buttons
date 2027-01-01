"""Constants for the LocalTuya Buttons integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "localtuya_buttons"
LOCALTUYA_DOMAIN: Final = "localtuya"

# Names of the events fired by the various LocalTuya forks. We listen to all of
# them; only the ones actually fired by the installed fork will ever match.
# Deliberately excludes bulk state-update events (e.g. localtuya_states_update),
# which fire on every poll and would produce false button presses.
DEFAULT_EVENT_NAMES: Final[list[str]] = [
    "localtuya_device_dp_triggered",
    "localtuya_device_triggered",
]

# The integrations that receive presses through the Tuya cloud. Both announce an
# update of a device with this dispatcher signal, followed by the device id.
CLOUD_DOMAINS: Final = ("tuya", "xtend_tuya")
CLOUD_SIGNAL: Final = "tuya_entry_update"

# A press arrives both from LocalTuya and through the cloud. The first one is used
# and the other one is ignored when it comes, or was pressed, within this many
# seconds.
DEFAULT_DUPLICATE_WINDOW: Final = 1.0
MAX_DUPLICATE_WINDOW: Final = 10

# Nobody presses a button again this soon (in seconds), so it is the same press
# announced by the other cloud integration.
CLOUD_REPEAT: Final = 0.2

# A cloud report older than this many seconds is not a press that has just happened.
CLOUD_MAX_AGE: Final = 10

# How long learn mode waits for a button press, in seconds.
LEARN_TIMEOUT: Final = 60

# Config entry options keys
CONF_BUTTONS: Final = "buttons"
CONF_EVENT_NAMES: Final = "event_names"
CONF_CLOUD: Final = "cloud"
CONF_DUPLICATE_WINDOW: Final = "duplicate_window"

# Per-button keys. Every button carries its own device information, so a single
# config entry can span all LocalTuya devices in the installation.
CONF_ID: Final = "id"
CONF_NAME: Final = "name"
CONF_DP: Final = "dp"
CONF_VALUE: Final = "value"
CONF_DEVICE_ID: Final = "device_id"
CONF_DEVICE_NAME: Final = "device_name"
CONF_REGISTRY_ID: Final = "registry_id"
CONF_EVENT_TYPE: Final = "event_type"

# Only used when migrating entries created before Home Assistant 2026.8 made
# device identifiers unique per config entry.
CONF_IDENTIFIERS: Final = "identifiers"

# Where a press came from
SOURCE_CLOUD: Final = "cloud"
SOURCE_LOCAL: Final = "local"

# Entity attributes
ATTR_DEVICE_ID: Final = "device_id"
ATTR_DP: Final = "dp"
ATTR_VALUE: Final = "value"
ATTR_SOURCE: Final = "source"
# Home Assistant 2026.12 renamed this attribute from multi_press_count to
# press_count. Both are sent, so automations using the old name keep working.
ATTR_PRESS_COUNT: Final = "press_count"
ATTR_MULTI_PRESS_COUNT: Final = "multi_press_count"
