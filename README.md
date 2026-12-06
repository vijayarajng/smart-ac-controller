# Smart AC Controller

**Cool down fast, then let Dry mode keep you comfortable for less energy.**

In a humid climate, a lot of what makes a room feel hot is the humidity, not just the temperature. Your AC's **Dry** mode removes that moisture and gives much of the comfort of full cooling while using less energy. Dry mode on its own is slow to bring a hot room down, though, so most people leave the AC on Cool and pay for it.

Smart AC Controller wraps the AC you already have in Home Assistant and does the switching for you:

1. **Jump-start with Cool.** It starts the AC cooling toward a low setpoint, so a hot room comes down quickly.
2. **Switch to Dry at your target.** Once the room reaches the temperature you set, it hands over to Dry mode, which holds the room comfortable on less energy.
3. **Drop to Fan only if the room gets too cold**, to save even more.
4. **Cool again if the room warms back up** past your target by a margin you choose, then repeat.

You set the target once. The controller handles the rest.

**A good fit if** you live somewhere warm and humid, and you want a room that feels comfortable without running the AC at full cooling all day.
**Not much use if** your climate is dry. Dry mode saves energy by removing humidity, so the benefit comes from there being humidity to remove.

Also:

- Use any temperature sensor in the room, or the AC's own reading.
- Fan and swing settings pass through from the wrapped AC.
- Set it up from the Home Assistant UI. No YAML needed.

<!-- ha-marketplace:exclude-start -->
## Install

### HACS (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vijayarajng&repository=smart-ac-controller&category=integration)

1. In HACS, open the top-right menu > **Custom repositories**, add
   `https://github.com/vijayarajng/smart-ac-controller` with type **Integration**
   (or use the button above).
2. Find **Smart AC Controller** in HACS and select **Download**.
3. Restart Home Assistant.

### Manual

1. Download the [latest release](https://github.com/vijayarajng/smart-ac-controller/releases/latest) and extract it.
2. Copy `custom_components/smart_ac_controller` into your `config/custom_components/` folder.
3. Restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

## Set it up

1. Go to **Settings > Devices & services > Add integration** and choose **Smart AC Controller**.
2. Pick the climate entity for your AC, for example `climate.bedroom_ac`.
3. Adjust the settings if you want. The defaults suit most rooms. Select **Submit**.

The controller appears as a climate entity you can use on dashboards and in automations. Set it to **Auto** to start the cycle. **Cool**, **Dry**, **Fan only** and **Off** still work by hand, and turn the automatic cycle off.

### Settings

| Setting | Default | What it does |
| --- | --- | --- |
| Name | `Smart AC Controller` | The name of the controller entity. |
| Climate entity | required | The AC to control. It can't be changed after setup. |
| Temperature sensor | none | Optional. Uses this sensor's reading instead of the AC's. |
| Dry setpoint | `24` | Your target temperature. Drying starts when the room reaches it. Must be higher than the cooling setpoint. |
| Cooling setpoint | `18` | The temperature the AC aims for while cooling. |
| Fan-only delta | `2` | Switch to fan only when the room is this many degrees below the dry setpoint. |
| Back-to-cool delta | `2` | Switch back to cool when the room is this many degrees above the dry setpoint. |
| Polling interval | `0` | Seconds between temperature checks. `0` reacts only to changes in the sensor or AC. |

**To change a setting later**, open the controller under **Devices & services** and choose **Configure**. It reloads when you save. Everything except the AC can be changed. To control a different AC, add a new controller.

> **One controller per AC.** Adding a second controller for the same AC is refused.

## Troubleshooting

- **The controller doesn't switch modes.** Check the Home Assistant log (Settings > System > Logs) for `smart_ac_controller` messages. A setting that is out of range or misspelled is reported there.
- **The AC doesn't have Dry or Fan only.** The controller can only use modes the AC supports. Look at the AC's `hvac_modes` attribute in Developer tools.
- **I set up the same AC in YAML and in the UI.** That creates two controllers. Remove the YAML entry and restart.

## YAML (alternative)

You can also configure controllers in `configuration.yaml`. UI setup is simpler, and the settings table above applies to both.

```yaml
smart_ac_controller:
  - name: Bedroom AC Controller
    target_climate: climate.bedroom_ac
    temperature_sensor: sensor.bedroom_temperature  # optional
    target_temperature: 24     # dry setpoint
    low_setpoint: 18           # used while cooling
    delta: 2                   # optional, sets both thresholds
    delta_fan: 1.5             # optional, fan-only threshold
    delta_cool: 3.0            # optional, back-to-cool threshold
    poll_interval: 30          # optional, seconds; 0 disables polling
    unique_id: bedroom_ac_controller  # optional
```

`delta` sets both thresholds unless `delta_fan` and `delta_cool` are given separately. YAML controllers and UI controllers are independent, so remove the YAML entry before adding a UI controller for the same AC.

The older `climate:` form still works:

```yaml
climate:
  - platform: smart_ac_controller
    smart_ac_controller:
      - name: Bedroom AC Controller
        target_climate: climate.bedroom_ac
```

## Development

```bash
pip install -r requirements_test.txt
pytest
```

## License

[MIT](LICENSE)
