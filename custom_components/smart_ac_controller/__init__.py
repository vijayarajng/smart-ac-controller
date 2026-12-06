"""
Smart AC Controller integration.

This integration exposes a climate entity that wraps an existing climate device.
Its auto mode switches between cooling, drying, and fan‑only modes based on the
ambient temperature and a user‑defined dry setpoint. A low setpoint is used
whenever cooling is required. When the temperature crosses configurable
thresholds around the dry setpoint, the entity cycles the wrapped climate
between cool, dry and fan‑only modes. Optionally, an external sensor can supply the current
temperature instead of the wrapped climate device.  The controller can also
poll the temperature at a configurable interval (in seconds) if the
underlying devices do not push state updates reliably.

The preferred way to set up a controller is from the UI (Settings > Devices &
services > Add integration > Smart AC Controller). YAML remains supported:
add a section like the following to your `configuration.yaml`:

```yaml
smart_ac_controller:
  - name: Bedroom AC Controller
    target_climate: climate.bedroom_ac
    # optional external sensor
    temperature_sensor: sensor.bedroom_temperature
    # dry setpoint used by the controller; restored from the wrapper state
    target_temperature: 24
    # low setpoint used when cooling
    low_setpoint: 18
    # optional unified delta for switching to fan and back to cool
    delta: 2
    # separate deltas for switching thresholds (overrides `delta` if set)
    delta_fan: 1.5    # switch to fan‑only when below target − delta_fan
    delta_cool: 3.0   # switch back to cool when above target + delta_cool
    # optional polling interval in seconds; 0 disables polling
    poll_interval: 30
    # optional unique id to register this entity for UI management
    unique_id: bedroom_ac_controller
```

See `climate.py` for details.
"""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import discovery
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .schema import CONTROLLERS_SCHEMA

PLATFORMS = [Platform.CLIMATE]

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = vol.Schema({DOMAIN: CONTROLLERS_SCHEMA}, extra=vol.ALLOW_EXTRA)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Smart AC Controller integration from YAML config."""
    if DOMAIN not in config:
        return True

    # Forward the validated controllers to the climate platform.
    hass.async_create_task(
        discovery.async_load_platform(
            hass, "climate", DOMAIN, {DOMAIN: config[DOMAIN]}, config
        )
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Smart AC Controller from a config entry."""
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
