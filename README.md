# Smart AC Controller

A Home Assistant climate entity that wraps an existing AC climate device and automatically cycles it between **cool**, **dry** and **fan only** modes based on room temperature.

- Sets the wrapped device to `cool` with a low setpoint when cooling is needed.
- Switches to `dry` at the target (dry) setpoint.
- Switches to `fan_only` when the room falls `delta_fan` degrees below the target.
- Switches back to `cool` when the room rises `delta_cool` degrees above the target.
- Optional external temperature sensor, and optional polling interval.
- Forwards fan and swing modes from the wrapped device.

## Installation

### HACS (recommended)

1. In HACS, open **Custom repositories** and add `https://github.com/vijayarajng/smart-ac-controller` as an **Integration**.
2. Install **Smart AC Controller** and restart Home Assistant.

### Manual

Copy `custom_components/smart_ac_controller/` into your Home Assistant `config/custom_components/` folder and restart.

## Configuration

### UI setup (recommended)

1. Go to **Settings > Devices & services > Add integration** and choose **Smart AC Controller**.
2. Pick the climate entity to control and adjust the settings:

| Field | Default | Description |
| --- | --- | --- |
| Name | `Smart AC Controller` | Entity name. |
| Climate entity | required | The climate entity to control. Cannot be changed later. |
| Temperature sensor | — | Optional temperature sensor used instead of the wrapped device's temperature. |
| Dry setpoint | `24` | Target temperature while drying. Must be higher than the cooling setpoint. |
| Cooling setpoint | `18` | Setpoint used in cool mode. |
| Fan-only delta | `2` | Degrees below the dry setpoint before switching to fan only. |
| Back-to-cool delta | `2` | Degrees above the dry setpoint before switching back to cool. |
| Polling interval | `0` | Seconds between temperature checks. `0` relies on state-change events. |

Add one controller per climate entity; a second one for the same climate entity is rejected.

To change a setting later, open the controller under **Devices & services** and choose **Configure**. The controller reloads when you save. Everything except the climate entity can be changed; to control a different climate entity, add a new controller.

### YAML (alternative)

YAML configuration remains fully supported. Add this to `configuration.yaml`:

```yaml
smart_ac_controller:
  - name: Bedroom AC Controller
    target_climate: climate.bedroom_ac
    temperature_sensor: sensor.bedroom_temperature  # optional
    target_temperature: 24     # dry setpoint
    low_setpoint: 18           # used while cooling
    delta: 2                   # optional, sets both thresholds
    delta_fan: 1.5             # optional, switch to fan_only below target - delta_fan
    delta_cool: 3.0            # optional, switch back to cool above target + delta_cool
    poll_interval: 30          # optional, seconds; 0 disables polling
    unique_id: bedroom_ac_controller  # optional
```

| Option | Default | Description |
| --- | --- | --- |
| `target_climate` | required | The climate entity to control. |
| `temperature_sensor` | — | External sensor used instead of the wrapped device's temperature. |
| `name` | `Smart AC Controller` | Entity name. |
| `target_temperature` | `24` | Dry setpoint. |
| `low_setpoint` | `18` | Setpoint used in cool mode. |
| `delta` | `2` | Sets both `delta_fan` and `delta_cool` unless they are given separately. |
| `delta_fan` | `2` | Degrees below target before switching to fan only. |
| `delta_cool` | `2` | Degrees above target before switching back to cool. |
| `poll_interval` | `0` | Polling interval in seconds. `0` relies on state-change events. |
| `unique_id` | — | Enables UI management of the entity (name, area, icon). |

YAML controllers and UI controllers are independent. If you add a UI controller for a climate entity that is already configured in YAML, you get two controller entities, so remove the YAML entry first.

The configuration is validated when Home Assistant loads it, so a missing `target_climate` or a misspelled option is reported in the log instead of being ignored.

#### Legacy form

The older form under `climate:` is still supported:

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
