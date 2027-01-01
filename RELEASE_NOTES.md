## v1.3.0

### New

- **Presses through the Tuya cloud.** If the Tuya integration or Xtend Tuya is installed, the buttons also react to presses that come through it, so they work even when LocalTuya loses the device. The same entities fire, so automations stay as they are.
- The first of the two presses is used at once, the other one is ignored when it comes within one second. The time can be changed. Quick presses in a row are neither lost nor used twice, even when the cloud is slow.
- Learn mode also hears presses that come through the cloud.
- **Settings** in the configuration dialog turn the cloud off and change the time.
- The `source` attribute says whether the press came from LocalTuya (`local`) or from the cloud (`cloud`).

## v1.2.0

### Fixes

- Closing the dialog no longer leaves a warning in the log.
- **Wait for another press** ignores a sensor for good, not only the reading it reported.
- Learning listens to the events set in `event_names`, like the buttons do.
- The link to a LocalTuya device survives removing and adding it again in LocalTuya.
- A button entered by hand with the value `true` or `false` reacts.
- Nothing keeps listening when the setup fails.

### Documentation

- The integration needs LocalTuya from xZetsubou; the original one does not fire the necessary events.

## v1.1.0

### New

- Diagnostics can be downloaded from the page of the integration. Names and device IDs are hidden.
- Multi-press events carry the `press_count` attribute, the name used since Home Assistant 2026.12. The older `multi_press_count` is still sent, so existing automations keep working.

### Fixed

- The integration no longer depends on a constant that Home Assistant removes in 2027.5, which would have stopped it from loading.

### Changed

- Added the category shown in the Home Assistant Marketplace.
- Releases now include `localtuya_buttons.zip`, which HACS installs.

### Development

- The installation steps in the README are hidden in the Home Assistant Marketplace.
- Tightened the permissions of the GitHub workflows, pinned the actions they use and added a security policy.
- Added tests, linting and Dependabot.

## v1.0.0

First release of **LocalTuya Buttons** — an integration that turns LocalTuya scene switches and multi-gesture buttons into proper Home Assistant `event` entities.

### What it does

LocalTuya fires a bus event whenever a datapoint changes. You can hang a template sensor off that, but automations then fill up with opaque device IDs and datapoint numbers, one template block per button — and re-configuring a switch renumbers the datapoints you hard-coded in a dozen places.

This integration listens to the same event and gives you `event.kitchen_switch_dinner` instead. It opens no connection to the Tuya device, so it cannot interfere with LocalTuya's single local TCP session.

### New

- **Learn mode.** The config flow says *press the button now* and continues by itself the moment a press arrives, then asks only for a name. The device is read from the event, so each button is filed under the right switch automatically.
- **It tells you what it caught.** LocalTuya events are a shared bus, so the first thing to arrive may be a thermometer rather than your button. The naming form spells out device, Tuya device ID, datapoint and value, and offers *Wait for another press* — the rejected signal is then ignored for the rest of the session, so a chatty sensor cannot keep winning the race.
- **One entity per gesture.** An entity is a *(device, datapoint, value)* combination, so a six-gang scene switch becomes six entities and a button with single/double/long press becomes three. Telling short and long press apart in an automation needs no conditions — just point it at the right entity.
- **Repeated presses work.** The state is a timestamp, so pressing the same button twice is detected both times. A plain sensor would not change value and the second press would go unnoticed.
- **Standard button event types.** Each button maps to `press_end`, `long_press_end` or `multi_press_end`, guessed from the datapoint value and overridable in the UI, so generic button automations and the frontend's trigger suggestions work.
- **Exact device matching.** Two identical switches will happily report the same datapoint and value; matching on the Tuya device ID keeps them from triggering each other's buttons.
- **Devices that make sense.** One device per physical switch, named after its LocalTuya counterpart, linked to it with `via_device_id`, with the Tuya device ID shown as the serial number. Renaming the LocalTuya device carries over.
- **Manual entry** for datapoints that cannot be learned, and clean removal — deleting a button takes its entity with it, and a device left with no buttons goes too.
- Czech and English UI.

### Requirements

- Home Assistant **2026.8** or newer.
- LocalTuya — either [xZetsubou/hass-localtuya](https://github.com/xZetsubou/hass-localtuya) or [rospogrigio/localtuya](https://github.com/rospogrigio/localtuya). Both event names are listened to and the payload is parsed tolerantly, so either fork works.

> LocalTuya only fires an event for a datapoint that is configured as an entity on the device. If a button does nothing in learn mode, add its datapoint in LocalTuya first — a sensor is the least intrusive — and try again.

### Upgrading

Nothing to do; this is the first release.

### Installation

Add `https://github.com/metaathron/ha-localtuya-buttons` to HACS as a custom repository (category *Integration*), install, restart Home Assistant, then add the integration from Settings → Devices & services.
