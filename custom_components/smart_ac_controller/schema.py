"""Configuration schema for the Smart AC Controller integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_DELTA,
    CONF_DELTA_COOL,
    CONF_DELTA_FAN,
    CONF_LOW_SETPOINT,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_TARGET_CLIMATE,
    CONF_TARGET_TEMPERATURE,
    CONF_TEMPERATURE_SENSOR,
    CONF_UNIQUE_ID,
    DEFAULT_LOW_SETPOINT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TARGET_TEMPERATURE,
)

# Schema for a single controller entry.
CONTROLLER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TARGET_CLIMATE): cv.entity_id,
        vol.Optional(CONF_TEMPERATURE_SENSOR): cv.entity_id,
        vol.Optional(CONF_NAME, default="Smart AC Controller"): cv.string,
        vol.Optional(
            CONF_TARGET_TEMPERATURE, default=DEFAULT_TARGET_TEMPERATURE
        ): vol.Coerce(float),
        vol.Optional(CONF_LOW_SETPOINT, default=DEFAULT_LOW_SETPOINT): vol.Coerce(
            float
        ),
        # Legacy single delta option. If provided, it is used for both the fan
        # and cool thresholds unless the separate deltas are set.
        vol.Optional(CONF_DELTA): vol.Coerce(float),
        # Separate delta options for the fan and cool thresholds.
        vol.Optional(CONF_DELTA_FAN): vol.Coerce(float),
        vol.Optional(CONF_DELTA_COOL): vol.Coerce(float),
        # Periodic temperature polling interval in seconds; 0 disables polling.
        vol.Optional(CONF_POLL_INTERVAL, default=DEFAULT_POLL_INTERVAL): vol.All(
            vol.Coerce(float), vol.Range(min=0)
        ),
        # Optional unique_id so the entity can be edited from the UI
        # (name, area, icon, etc.).
        vol.Optional(CONF_UNIQUE_ID): cv.string,
    }
)

# One controller or a list of controllers.
CONTROLLERS_SCHEMA = vol.All(cv.ensure_list, [CONTROLLER_SCHEMA])


def validate_setpoints(config: Mapping[str, Any]) -> str | None:
    """Return a config flow error key if the setpoints are inconsistent."""
    if config[CONF_LOW_SETPOINT] >= config[CONF_TARGET_TEMPERATURE]:
        return "low_setpoint_not_below_target"
    return None


def entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return the effective settings of a config entry (data overlaid by options)."""
    return {**entry.data, **entry.options}
