# Changelog

## 1.0.0

First release.

### Added

- `event` entities for LocalTuya buttons, one per *(device, datapoint, value)* combination. A six-gang scene switch (six datapoints, value `scene`) and a single button reporting single/double/long press (one datapoint, three values) are both covered by the same model. The state is a timestamp, so pressing the same button repeatedly is detected correctly — unlike a template sensor, whose value would not change.
- **Learn mode** in the config flow: the flow waits for a press and continues by itself as soon as one is detected, then asks only for a name. Device, datapoint and value are read from the event.
- The naming step lists exactly what was captured — device, Tuya device ID, datapoint, value — with a *Wait for another press* option. Rejected signals are ignored for the rest of the session, so a chatty sensor sharing the LocalTuya event bus cannot keep winning the race. Signals already bound to a button are skipped too.
- **Manual entry** for datapoints that cannot be learned: name, device picker, free-text Tuya device ID, datapoint and value. The picker decides which device the entity lands on, the ID decides which events it reacts to.
- Exact matching on the Tuya device ID, so two switches reporting the same datapoint and value never trigger each other's buttons. Every button requires an ID; learn mode ignores events that carry none, and manual entry asks for one when the picked device cannot supply it.
- Standard `ButtonEventType` mapping (`press_end`, `long_press_end`, `multi_press_end`), guessed from the datapoint value and overridable in the UI. `multi_press_end` carries a `multi_press_count` attribute.
- One device per physical switch, keyed on the Tuya device ID, named after the LocalTuya device and linked to it with `via_device_id`. The name is re-read at startup, so renaming the LocalTuya device carries over, and the Tuya device ID is exposed as `serial_number` so it shows up on the device page.
- `device_id`, `dp` and `value` exposed as entity attributes and in the fired event data.
- Removing a button deletes its entity from the registry, and a device left with no buttons is removed with it. Unused devices can also be deleted from the UI.
- Brand icon and logo, shipped in the integration's `brand/` directory — supported directly since [Home Assistant 2026.3](https://developers.home-assistant.io/blog/2026/02/24/brands-proxy-api), so no submission to `home-assistant/brands` is needed.
- Czech and English translations.

### Notes

- Requires Home Assistant 2026.8 or newer. The integration relies on `ButtonEventType` and on the [post-2026.8 device model](https://developers.home-assistant.io/blog/2026/07/21/device-registry-single-config-entry/), where a device belongs to exactly one config entry.
- Works with both [xZetsubou/hass-localtuya](https://github.com/xZetsubou/hass-localtuya) and [rospogrigio/localtuya](https://github.com/rospogrigio/localtuya). Both `localtuya_device_dp_triggered` and `localtuya_device_triggered` are listened to, and the event payload is parsed tolerantly (`dp`/`dp_id`, `value`/`dp_value`, `device_id`/`dev_id`).
- Bulk state-update events are deliberately ignored — they fire on every poll and would produce false button presses.
- Opens no connection to the Tuya device. It only reads the Home Assistant event bus, so it cannot interfere with LocalTuya's single local TCP session.
- LocalTuya only fires an event for a datapoint that is configured as an entity on the device. A button whose datapoint is not configured there will never be seen.
