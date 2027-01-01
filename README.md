# LocalTuya Buttons – Home Assistant Integration

Custom integration for Home Assistant that turns LocalTuya scene switches and multi-gesture buttons into proper `event` entities — with real names, grouped per switch, and configured by **pressing the button** instead of typing datapoint numbers.

## Source project

<https://github.com/xZetsubou/hass-localtuya>

---

## Why

LocalTuya fires a bus event whenever a datapoint changes:

```yaml
event_type: localtuya_device_dp_triggered
event_data:
  device_id: bfa1b2c3d4e5f60718
  dp: "1"
  value: scene
```

You can hang a template sensor off that, but automations then end up full of opaque device IDs and datapoint numbers, one template block per button. That does not scale past a handful of buttons, and re-configuring a switch renumbers the datapoints you have hard-coded in a dozen places.

This integration listens to the same event and gives you `event.kitchen_switch_dinner` instead.

---

<!-- ha-marketplace:exclude-start -->
## Installation

### Installation via the Home Assistant Marketplace / HACS

1. Open this repository in your Home Assistant. It is added as a custom repository if it is not in the catalog yet:

[![Open this repository in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=metaathron&repository=ha-localtuya-buttons&category=integration)

2. Install the integration and restart Home Assistant.
3. Set up the integration using the UI:

[![Add Integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=localtuya_buttons)

### Manual Installation

1. Download `localtuya_buttons.zip` from the [latest release](https://github.com/metaathron/ha-localtuya-buttons/releases/latest).
2. Extract it to `custom_components/localtuya_buttons` in the configuration directory of Home Assistant.
3. Restart Home Assistant.
4. Set up the integration using the button above.
<!-- ha-marketplace:exclude-end -->

---

## Requirements

- Home Assistant 2026.8 or newer. The integration uses `ButtonEventType` and the [post-2026.8 device model](https://developers.home-assistant.io/blog/2026/07/21/device-registry-single-config-entry/), where a device belongs to exactly one config entry.
- LocalTuya from [xZetsubou/hass-localtuya](https://github.com/xZetsubou/hass-localtuya). The original [rospogrigio/localtuya](https://github.com/rospogrigio/localtuya) does not fire the events this integration needs.

> **Important:** LocalTuya only fires an event for a datapoint that is configured as an entity on the device. If a button does nothing in learn mode, add its datapoint in LocalTuya first — any entity type will do, a sensor is the least intrusive — and try again.

---

## Setup

The integration is added **once** and holds every button in the installation, across all your LocalTuya devices. Each button remembers which device it belongs to, so there is nothing to pick up front.

You are shown a menu with two ways to add a button.

### Learn a button

The flow says *press the button now* and waits up to 60 seconds. The moment a press is detected it continues by itself to a form which spells out what was caught — device, Tuya device ID, datapoint, value — and asks for a name. The device comes from the event, so the button is filed under the right switch automatically. Type *Dinner*, submit, and you are back at the menu.

LocalTuya events are a shared bus, so the first thing that arrives is not necessarily your button — a thermometer reporting a reading looks much the same. That is why the form shows the details. If it caught the wrong thing, tick **Wait for another press**: that signal is then ignored for the rest of the session, so a chatty sensor cannot keep winning the race. Signals already bound to a button are skipped too, so an accidental repeat of a known button will not hijack the step.

The form also picks an **interaction type** — short, long or multi press — guessed from the value (`press_hold` → long press, `double_click` → multi press). It feeds the standard `ButtonEventType` vocabulary that generic automations and the frontend's trigger suggestions use. It does not affect which signal triggers the entity, so a wrong guess is harmless.

### Add a button manually

One form with everything: name, a device picker, a free-text Tuya device ID, the datapoint and the value. Fill in the picker, the ID, or both:

| You provide | Device is named after | Events matched |
|---|---|---|
| Device picker only | the picked device | that device's ID |
| ID only, ID is known | the matching LocalTuya device | that ID |
| ID only, ID is unknown | `Tuya <id>`, with no link | that ID |
| Both | the picked device | the typed ID |

Every button needs a Tuya device ID. It is what tells two switches apart — they will happily report the same datapoint and value — so matching is exact and a button never fires for a device it was not configured for. If the picked device carries no recognisable ID, the form asks you to type one.

Choose *Finish* when done. Buttons can be added or removed later through **Configure** on the integration card. Removing a button deletes its entity from the registry too, and a device left without buttons goes with it — nothing lingers as permanently unavailable.

---

## Devices & Entities

Each button — or each gesture of a button — becomes one `event` entity with `device_class: button`. An entity is defined by a *(device, datapoint, value)* combination, which covers both shapes of hardware with the same model:

- A six-gang scene switch reports six datapoints with the value `scene` → six entities.
- A single button reporting `single_click` / `double_click` / `press_hold` on one datapoint → three entities.

The state is a timestamp, so pressing the same button repeatedly is detected correctly — unlike a plain sensor, whose value would not change. Attributes expose `device_id`, `dp` and `value`, and the same three are included in the fired event data.

Home Assistant 2026.8 restricts every device to a single config entry, so an integration can no longer put its entities on another integration's device card. This integration therefore creates one device per physical switch, keyed on the Tuya device ID, and points it at the LocalTuya device with `via_device_id`.

In practice each switch appears twice in the device list — once from LocalTuya with its switches and sensors, once from here with its buttons — and the button device shows the LocalTuya one as its connection. The name is read from the LocalTuya device at startup, so renaming it there carries over. The Tuya device ID is exposed as the device's serial number, so it is visible on the device page without digging through entity attributes.

---

## Using it in automations

```yaml
automation:
  - alias: "Kitchen — dinner scene"
    triggers:
      - trigger: state
        entity_id: event.kitchen_switch_dinner
    actions:
      - action: scene.turn_on
        target:
          entity_id: scene.kitchen_dinner
```

Because each gesture is its own entity, telling short and long press apart needs no conditions — just point the automation at the right entity.

If you prefer one automation per switch, trigger on all of its entities and branch on `trigger.entity_id`:

```yaml
automation:
  - alias: "Kitchen switch"
    triggers:
      - trigger: state
        entity_id:
          - event.kitchen_switch_dinner
          - event.kitchen_switch_movie
          - event.kitchen_switch_off
    actions:
      - choose:
          - conditions: "{{ trigger.entity_id == 'event.kitchen_switch_dinner' }}"
            sequence: ...
```

---

## Presses through the Tuya cloud

If the [Tuya](https://www.home-assistant.io/integrations/tuya/) integration or [Xtend Tuya](https://github.com/azerty9971/xtend_tuya) knows the same device, its presses fire the same entities. The buttons then work even when LocalTuya loses the device.

- The first press is used at once, no matter where it comes from. The same press from the other source is ignored when it arrives within one second. A slower cloud does not matter either, because it says when the button was pressed.
- Every press is paired with one copy only, so quick presses in a row all count.
- Buttons are paired by the Tuya device ID, the datapoint and the gesture (`single_click` is `click` in the cloud, `long_press` is `press`).
- The `source` attribute is `local` or `cloud`.
- Learn mode hears both sides too, so a button can be learned even when LocalTuya has lost the device. The device has to be added in LocalTuya.
- Under **Configure → Settings** you can turn the cloud off and change the time.
- Nothing helps when the button itself is offline, for example when a Zigbee gateway stops working. Neither side hears about the press then.

---

## Features

- Single config entry for the whole installation — add the integration once, manage every button from one place.
- Learn mode that advances by itself on a press, with protection against picking up unrelated traffic on the LocalTuya event bus.
- Manual entry for datapoints that cannot be learned.
- Standard `ButtonEventType` mapping, guessed from the datapoint value and overridable per button. `multi_press_end` carries a `press_count` attribute (also available under its older name `multi_press_count`).
- Devices named after, and linked to, their LocalTuya counterparts, with names kept in sync.
- Removed buttons take their entities with them; emptied devices are cleaned up.
- Presses from the Tuya cloud as a second source, without duplicates; can be turned off.
- Czech and English UI.

---

## Notes

- **No connection is opened to the Tuya device.** The integration only reads the Home Assistant event bus, so it cannot interfere with LocalTuya's single local TCP session — the reason a second integration talking to the device directly would be a bad idea.
- Both `localtuya_device_dp_triggered` and `localtuya_device_triggered` are listened to, and the payload is parsed tolerantly (`dp`/`dp_id`, `value`/`dp_value`, `device_id`/`dev_id`), so other forks of LocalTuya that fire such events work too. Bulk state-update events are deliberately ignored — they fire on every poll and would produce false button presses.
- The event names are stored in the config entry option `event_names` and can be edited in `.storage/core.config_entries` if your fork uses something else.

---

## Troubleshooting

**Nothing is detected in learn mode.** Open Developer tools → Events, listen to `localtuya_device_dp_triggered`, and press the button. If nothing arrives, the datapoint is not configured as an entity in LocalTuya.

**Learn mode catches the wrong thing.** Tick *Wait for another press* on the naming form. The rejected signal is ignored for the rest of the session.

**Enable debug logging:**

```yaml
logger:
  logs:
    custom_components.localtuya_buttons: debug
```

---

## Support

If you find this integration useful, you can support the development:

[![Buy Me a Coffee](https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://buymeacoffee.com/metaathron)

---

## License

This project is licensed under the MIT License.

Copyright (c) 2026 [metaathron](https://github.com/metaathron/)

You are free to use, modify, and distribute this software in accordance with the MIT License.

If you find this project useful, attribution and a link back to the original repository are appreciated:
<https://github.com/metaathron/ha-localtuya-buttons>
