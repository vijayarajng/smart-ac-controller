"""Config flow and options flow for the Smart AC Controller integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_DELTA_COOL,
    CONF_DELTA_FAN,
    CONF_LOW_SETPOINT,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_TARGET_CLIMATE,
    CONF_TARGET_TEMPERATURE,
    CONF_TEMPERATURE_SENSOR,
    DEFAULT_DELTA_COOL,
    DEFAULT_DELTA_FAN,
    DEFAULT_LOW_SETPOINT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TARGET_TEMPERATURE,
    DOMAIN,
)
from .schema import entry_config, validate_setpoints

DEFAULT_NAME = "Smart AC Controller"


def _number(
    minimum: float, maximum: float, step: float, unit: str | None
) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _settings_schema(hass: HomeAssistant) -> dict[vol.Marker, Any]:
    """Return the fields shared by the user step and the options step."""
    unit = hass.config.units.temperature_unit
    if unit == UnitOfTemperature.FAHRENHEIT:
        temp_range, delta_max = (50.0, 95.0), 18.0
    else:
        temp_range, delta_max = (10.0, 35.0), 10.0
    temperature = _number(*temp_range, 0.5, unit)
    delta = _number(0.0, delta_max, 0.5, unit)

    return {
        vol.Required(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector(),
        vol.Optional(CONF_TEMPERATURE_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class="temperature"
            )
        ),
        vol.Required(
            CONF_TARGET_TEMPERATURE, default=DEFAULT_TARGET_TEMPERATURE
        ): temperature,
        vol.Required(CONF_LOW_SETPOINT, default=DEFAULT_LOW_SETPOINT): temperature,
        vol.Required(CONF_DELTA_FAN, default=DEFAULT_DELTA_FAN): delta,
        vol.Required(CONF_DELTA_COOL, default=DEFAULT_DELTA_COOL): delta,
        vol.Required(
            CONF_POLL_INTERVAL, default=DEFAULT_POLL_INTERVAL
        ): _number(0, 3600, 1, "s"),
    }


def _normalize(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Store a cleared optional sensor as None so it overrides older values."""
    result = dict(user_input)
    result.setdefault(CONF_TEMPERATURE_SENSOR, None)
    return result


class SmartACConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Smart AC Controller."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SmartACOptionsFlow:
        """Return the options flow handler."""
        return SmartACOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_TARGET_CLIMATE])
            self._abort_if_unique_id_configured()

            if error := validate_setpoints(user_input):
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title=user_input[CONF_NAME], data=_normalize(user_input)
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_TARGET_CLIMATE): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="climate")
                ),
                **_settings_schema(self.hass),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


class SmartACOptionsFlow(OptionsFlowWithReload):
    """Change the settings of an existing controller; reloads the entry on save."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the settings."""
        errors: dict[str, str] = {}
        current = entry_config(self.config_entry)

        if user_input is not None:
            if error := validate_setpoints(user_input):
                errors["base"] = error
            else:
                return self.async_create_entry(data=_normalize(user_input))

        schema = vol.Schema(_settings_schema(self.hass))
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input if user_input is not None else current
            ),
            errors=errors,
        )
