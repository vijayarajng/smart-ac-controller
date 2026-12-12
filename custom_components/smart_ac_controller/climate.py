"""
Smart AC Controller climate entity.

This module defines a climate entity that wraps an existing climate device and
automatically cycles between cool, dry and fan‑only modes while the wrapper is
in auto mode. The user sets a single target temperature that
represents the desired dry setpoint, plus a lower cooling setpoint.  Two
separate deltas define the thresholds around the dry setpoint that trigger
mode changes:

* **Auto**: The wrapper runs the automatic cycle.
* **Cool**: During the automatic cycle, the wrapped device is set to
  `HVACMode.COOL` with the low setpoint.
* **Dry**: When the room cools to the target, the device switches to
  `HVACMode.DRY` and the dry setpoint (target temperature).
* **Fan only**: If the temperature drops further by `delta_fan` degrees
  below the target (i.e. `temperature < target − delta_fan`), the device
  enters `HVACMode.FAN_ONLY` to save energy.
* **Back to Cool**: While in fan mode, if the temperature rises by
  `delta_cool` degrees above the target (i.e. `temperature > target + delta_cool`),
  the cycle restarts by switching back to cool mode with the low setpoint.

An optional external temperature sensor can be provided. Otherwise the
controller uses the wrapped climate entity's `current_temperature` attribute.

The controller can also poll the current temperature at a configurable
interval if the underlying devices do not push updates reliably.  When
`poll_interval` is set to a value greater than zero, the entity will
periodically update its internal state and run the control loop at the
specified number of seconds between polls.  A value of zero disables
polling and relies solely on state change events.

Fan and swing modes exposed by the underlying climate device are
forwarded transparently: the entity reports the same `fan_mode`,
`fan_modes`, `swing_mode`, and `swing_modes` as the wrapped climate and
passes any changes through to the `climate.set_fan_mode` and
`climate.set_swing_mode` services.

The controller exposes the target (dry) setpoint as the climate entity's
`native_target_temperature`, restores that target from its own previous state, and
keeps the wrapped climate's cooling low setpoint separate. All interactions
with the underlying climate device are performed using the
`climate.set_temperature` and `climate.set_hvac_mode` services.

Refer to the Home Assistant climate documentation for supported HVAC modes
(`cool`, `dry`, `fan only`, etc.) and the actions
`climate.set_temperature` and `climate.set_hvac_mode` used here.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers import config_validation as cv
from homeassistant.const import ATTR_TEMPERATURE

from .const import (
    DOMAIN,
    CONF_TARGET_CLIMATE,
    CONF_TEMPERATURE_SENSOR,
    CONF_NAME,
    CONF_TARGET_TEMPERATURE,
    CONF_LOW_SETPOINT,
    CONF_DELTA,
    CONF_DELTA_FAN,
    CONF_DELTA_COOL,
    CONF_POLL_INTERVAL,
    CONF_UNIQUE_ID,
    DEFAULT_LOW_SETPOINT,
    DEFAULT_TARGET_TEMPERATURE,
    DEFAULT_DELTA,
    DEFAULT_DELTA_FAN,
    DEFAULT_DELTA_COOL,
    DEFAULT_POLL_INTERVAL,
)
from .schema import CONTROLLERS_SCHEMA, entry_config

try:
    from homeassistant.components.climate import RestoreClimate
except ImportError:
    from homeassistant.helpers.restore_state import RestoreEntity

    class RestoreClimate(ClimateEntity, RestoreEntity):
        """Restore state on Core versions without RestoreClimate."""

_LOGGER = logging.getLogger(__name__)

# Wait this long before repeating a mode the AC has not left since the last
# attempt. A command dropped while the AC is offline is retried once the
# reported mode changes, and again after this interval if it never does.
COMMAND_RETRY_SECONDS = 60

# Underlying HVAC mode -> internal cycle state. Off and unavailable are
# intentionally absent: a dropout must not forget the cycle, and switching
# the AC off by hand must not be overwritten here.
_DEVICE_MODE_TO_STATE = {
    HVACMode.COOL: "cooling",
    HVACMode.DRY: "drying",
    HVACMode.FAN_ONLY: "fan",
}

# Legacy configuration form:
#
#   climate:
#     - platform: smart_ac_controller
#       smart_ac_controller:
#         - name: ...
#
# The preferred form is the top-level `smart_ac_controller:` key, which is
# validated by CONFIG_SCHEMA in __init__.py and passed in via discovery_info.
PLATFORM_SCHEMA = cv.PLATFORM_SCHEMA.extend({vol.Required(DOMAIN): CONTROLLERS_SCHEMA})


async def async_setup_platform(
    hass: HomeAssistant,
    config: dict[str, Any],
    async_add_entities,
    discovery_info: Optional[dict[str, Any]] = None,
) -> None:
    """Set up Smart AC Controller climate entities from YAML configuration."""
    if discovery_info is not None:
        controllers = discovery_info.get(DOMAIN)
    else:
        controllers = config.get(DOMAIN)
    if not controllers:
        _LOGGER.warning("No Smart AC Controllers configured")
        return
    entities = []
    for conf in controllers:
        target_climate = conf[CONF_TARGET_CLIMATE]
        temperature_sensor = conf.get(CONF_TEMPERATURE_SENSOR)
        name = conf.get(CONF_NAME)
        target_temperature = conf.get(CONF_TARGET_TEMPERATURE, DEFAULT_TARGET_TEMPERATURE)
        low_setpoint = conf.get(CONF_LOW_SETPOINT, DEFAULT_LOW_SETPOINT)
        # Read delta options.  Legacy `delta` sets both thresholds if
        # separate values are not provided.
        delta_global = conf.get(CONF_DELTA)
        delta_fan = conf.get(CONF_DELTA_FAN)
        delta_cool = conf.get(CONF_DELTA_COOL)
        # If neither separate delta is defined, use the legacy delta (or default)
        if delta_fan is None and delta_cool is None:
            if delta_global is not None:
                delta_fan = delta_cool = float(delta_global)
            else:
                delta_fan = DEFAULT_DELTA_FAN
                delta_cool = DEFAULT_DELTA_COOL
        else:
            # If one side missing, fill using global delta or default for that side
            if delta_fan is None:
                delta_fan = float(delta_global) if delta_global is not None else DEFAULT_DELTA_FAN
            if delta_cool is None:
                delta_cool = float(delta_global) if delta_global is not None else DEFAULT_DELTA_COOL
        poll_interval = conf.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        unique_id = conf.get(CONF_UNIQUE_ID)
        entity = SmartACClimate(
            hass,
            name,
            target_climate,
            temperature_sensor,
            target_temperature,
            low_setpoint,
            delta_fan,
            delta_cool,
            poll_interval,
            unique_id,
        )
        entities.append(entity)
    async_add_entities(entities, update_before_add=True)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    """Set up a Smart AC Controller climate entity from a config entry."""
    conf = entry_config(entry)
    target_temperature = conf.get(CONF_TARGET_TEMPERATURE, DEFAULT_TARGET_TEMPERATURE)
    # The dry setpoint is restored across restarts, but a value the user has
    # just changed in the options must win over the restored one.
    applied = hass.data.setdefault(DOMAIN, {})
    restore_target = applied.get(entry.entry_id, target_temperature) == target_temperature
    applied[entry.entry_id] = target_temperature
    async_add_entities(
        [
            SmartACClimate(
                hass,
                conf.get(CONF_NAME, "Smart AC Controller"),
                conf[CONF_TARGET_CLIMATE],
                conf.get(CONF_TEMPERATURE_SENSOR),
                target_temperature,
                conf.get(CONF_LOW_SETPOINT, DEFAULT_LOW_SETPOINT),
                conf.get(CONF_DELTA_FAN, DEFAULT_DELTA_FAN),
                conf.get(CONF_DELTA_COOL, DEFAULT_DELTA_COOL),
                conf.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                entry.entry_id,
                restore_target,
            )
        ],
        update_before_add=True,
    )


class SmartACClimate(RestoreClimate):
    """A climate entity that automatically cycles AC modes based on temperature."""

    def __init__(
        self,
        hass: HomeAssistant,
        name: str,
        target_climate: str,
        temperature_sensor: Optional[str],
        target_temperature: float,
        low_setpoint: float,
        delta_fan: float,
        delta_cool: float,
        poll_interval: float,
        unique_id: Optional[str],
        restore_target: bool = True,
    ) -> None:
        self.hass = hass
        self._restore_target = restore_target
        self._name = name
        self._target_climate = target_climate
        self._temperature_sensor = temperature_sensor
        self._low_setpoint = low_setpoint
        # Separate thresholds for switching to fan mode and back to cool mode
        self._delta_fan = delta_fan
        self._delta_cool = delta_cool
        # Store unique_id (if provided) so that Home Assistant will register
        # this entity in the entity registry and allow UI management.  See
        # Home Assistant docs for guidance on unique IDs.
        if unique_id:
            self._attr_unique_id = unique_id
        # Polling interval in seconds.  When > 0, the entity will periodically
        # poll the current temperature and run the control loop.  A value of
        # 0 disables polling.
        self._poll_interval = poll_interval

        # Temperature and setpoint state
        self._target_temp: float = target_temperature
        self._current_temp: Optional[float] = None

        # hvac mode the user sees on this wrapper (cool/dry/fan_only/off)
        self._hvac_mode: HVACMode = HVACMode.OFF
        # internal state machine state: 'cooling', 'drying', 'fan'
        self._state: Optional[str] = None
        self._auto_cycle_active: bool = False
        # True while a climate service call is in progress. State events from
        # that call must not start another command; the loop runs once more
        # after the call returns.
        self._command_in_flight = False
        self._state_changed_during_command = False
        # command name -> (monotonic time sent, underlying state at that moment)
        self._last_command: dict[str, tuple[float, Optional[str]]] = {}

        # When the controller calls set_temperature on the underlying climate
        # (to apply the low setpoint), the climate integration will emit a
        # state change event with the new target temperature.  We don't want
        # to update our internal target setpoint in response to this event,
        # so we set this flag before issuing the service call and clear it
        # when the next climate state change arrives.
        self._ignore_next_target_update: bool = False

        # Device info: exposures of hvac_modes
        self._attr_hvac_modes = [
            HVACMode.AUTO,
            HVACMode.COOL,
            HVACMode.DRY,
            HVACMode.FAN_ONLY,
            HVACMode.OFF,
        ]

    @property
    def name(self) -> str:
        """Return the display name of the climate entity."""
        return self._name

    @property
    def native_temperature_unit(self) -> str:
        """Return the system unit used for configuration and climate state."""
        return self.hass.config.units.temperature_unit

    @property
    def native_target_temperature(self) -> float:
        """Return the user‑defined dry setpoint."""
        return self._target_temp

    @property
    def native_current_temperature(self) -> Optional[float]:
        """Return the current ambient temperature."""
        return self._current_temp

    if not hasattr(ClimateEntity, "native_temperature_unit"):
        temperature_unit = native_temperature_unit
        target_temperature = native_target_temperature
        current_temperature = native_current_temperature

    @property
    def hvac_mode(self) -> HVACMode:
        """Return current HVAC mode for the wrapper."""
        return self._hvac_mode

    # ---------------------------------------------------------------------
    # Fan mode properties and commands
    # ---------------------------------------------------------------------
    @property
    def fan_mode(self) -> Optional[str]:
        """Return the current fan mode of the wrapped climate device."""
        state = self.hass.states.get(self._target_climate)
        if state:
            return state.attributes.get("fan_mode")
        return None

    @property
    def fan_modes(self) -> Optional[list]:
        """Return the list of supported fan modes from the wrapped climate."""
        state = self.hass.states.get(self._target_climate)
        if state:
            modes = state.attributes.get("fan_modes")
            # Ensure the result is a list for Home Assistant
            if modes is None:
                return None
            # Some integrations might expose as tuple or other iterable
            return list(modes)
        return None

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Forward fan mode change requests to the wrapped climate."""
        # Use the climate.set_fan_mode service.  The underlying climate
        # integration is responsible for validating the fan mode.
        await self.hass.services.async_call(
            "climate",
            "set_fan_mode",
            {
                "entity_id": self._target_climate,
                "fan_mode": fan_mode,
            },
            blocking=True,
        )
        # Update our state to reflect changes from the underlying device
        self.async_write_ha_state()

    # ---------------------------------------------------------------------
    # Swing mode properties and commands
    # ---------------------------------------------------------------------
    @property
    def swing_mode(self) -> Optional[str]:
        """Return the current swing mode of the wrapped climate device."""
        state = self.hass.states.get(self._target_climate)
        if state:
            return state.attributes.get("swing_mode")
        return None

    @property
    def swing_modes(self) -> Optional[list]:
        """Return the list of supported swing modes from the wrapped climate."""
        state = self.hass.states.get(self._target_climate)
        if state:
            modes = state.attributes.get("swing_modes")
            if modes is None:
                return None
            return list(modes)
        return None

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        """Forward swing mode change requests to the wrapped climate."""
        await self.hass.services.async_call(
            "climate",
            "set_swing_mode",
            {
                "entity_id": self._target_climate,
                "swing_mode": swing_mode,
            },
            blocking=True,
        )
        self.async_write_ha_state()

    @property
    def hvac_action(self) -> Optional[str]:
        """Return the current action (cooling, drying, fan)."""
        # Map internal states to HVACAction strings
        from homeassistant.components.climate import HVACAction

        if self._hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self._state == "cooling":
            return HVACAction.COOLING
        if self._state == "drying":
            return HVACAction.DRYING
        if self._state == "fan":
            return HVACAction.FAN
        return HVACAction.IDLE

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to hass."""
        await super().async_added_to_hass()

        # Restore the wrapper's own dry target first. The wrapped climate's
        # target often contains the cooling low setpoint that this controller
        # applied, so it must not be treated as the source of truth.
        last_state = await self.async_get_last_state()
        restored_target = None
        if hasattr(self, "async_get_last_climate_data"):
            if (data := await self.async_get_last_climate_data()) is not None:
                restored_target = data.native_target_temperature
        elif last_state is not None:
            try:
                restored_target = float(last_state.attributes.get(ATTR_TEMPERATURE))
            except (ValueError, TypeError):
                pass
        if (
            self._restore_target
            and restored_target is not None
            and restored_target > self._low_setpoint
        ):
            self._target_temp = restored_target

        if last_state is not None:
            try:
                restored_mode = HVACMode(last_state.state)
            except ValueError:
                restored_mode = HVACMode.OFF

            if restored_mode in self._attr_hvac_modes:
                self._hvac_mode = restored_mode
                self._auto_cycle_active = restored_mode == HVACMode.AUTO

        # Initialize internal action from the underlying climate entity.
        underlying_state = self.hass.states.get(self._target_climate)
        if underlying_state:
            # Determine the hvac mode of the underlying climate and mirror it
            # on the controller only when we did not restore the wrapper's own
            # mode. Map unknown modes to OFF. The underlying climate entity's
            # state holds the hvac mode string (e.g. "cool", "dry",
            # "fan_only", "off").
            try:
                underlying_mode = underlying_state.state
                if underlying_mode in (HVACMode.COOL, HVACMode.DRY, HVACMode.FAN_ONLY, HVACMode.OFF):
                    # underlying_mode already matches our enumeration names
                    underlying_hvac_mode = HVACMode(underlying_mode)
                elif underlying_mode == "fan_only":
                    underlying_hvac_mode = HVACMode.FAN_ONLY
                else:
                    # Unsupported or unknown mode -> off
                    underlying_hvac_mode = HVACMode.OFF

                if last_state is None:
                    self._hvac_mode = underlying_hvac_mode
                    self._auto_cycle_active = False

                # Set internal state for hvac_action.  Do not call service
                if underlying_hvac_mode == HVACMode.COOL:
                    self._state = "cooling"
                elif underlying_hvac_mode == HVACMode.DRY:
                    self._state = "drying"
                elif underlying_hvac_mode == HVACMode.FAN_ONLY:
                    self._state = "fan"
                else:
                    self._state = None
            except Exception:  # guard against bad state values
                self._hvac_mode = HVACMode.OFF
                self._state = None
                self._auto_cycle_active = False
        else:
            # Default to off if we cannot read underlying state
            if last_state is None:
                self._hvac_mode = HVACMode.OFF
            self._state = None

        # Determine current temperature
        await self._async_update_current_temperature()

        # Register listeners for temperature changes
        if self._temperature_sensor:
            # Listen to updates on the external sensor
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass,
                    [self._temperature_sensor],
                    self._handle_temperature_change,
                )
            )
        # Always listen to the underlying climate for temperature changes
        self.async_on_remove(
            async_track_state_change_event(
                self.hass,
                [self._target_climate],
                self._handle_climate_change,
            )
        )

        # If polling is enabled, schedule a periodic task to poll the current
        # temperature and run the control loop.  We store the remove handle
        # returned by async_track_time_interval so we can cancel it when the
        # entity is removed.  Note: import is here to avoid circular import
        # issues in module top scope.
        if self._poll_interval and self._poll_interval > 0:
            from datetime import timedelta
            from homeassistant.helpers.event import async_track_time_interval

            async def poll_callback(now):
                await self._async_update_current_temperature()
                await self._async_control_loop()

            remove_handle = async_track_time_interval(
                self.hass,
                poll_callback,
                timedelta(seconds=self._poll_interval),
            )
            # Register for removal when entity is unloaded
            self.async_on_remove(remove_handle)

        # Immediately run the control loop once after startup so that the
        # controller reacts to the current temperature relative to the
        # thresholds.  This will not send commands if the hvac_mode is off.
        await self._async_control_loop()

    # ---------------------------------------------------------------------
    # Dynamic supported features
    # ---------------------------------------------------------------------
    @property
    def supported_features(self) -> int:
        """Return the set of supported features for this entity.

        Always includes target temperature.  If the wrapped climate exposes
        fan_modes or swing_modes attributes, the corresponding features are
        advertised as well.  This ensures the frontend shows controls only
        when supported by the underlying device.
        """
        features = ClimateEntityFeature.TARGET_TEMPERATURE
        state = self.hass.states.get(self._target_climate)
        if state:
            if state.attributes.get("fan_modes"):
                features |= ClimateEntityFeature.FAN_MODE
            if state.attributes.get("swing_modes"):
                features |= ClimateEntityFeature.SWING_MODE
        return features

    @callback
    async def _handle_temperature_change(self, event):
        """Handle updates from the external temperature sensor."""
        await self._async_update_current_temperature()
        if self._command_in_flight:
            self._state_changed_during_command = True
            return
        await self._async_control_loop()

    @callback
    async def _handle_climate_change(self, event):
        """Handle updates from the underlying climate entity."""
        new_state = event.data.get("new_state")
        if new_state is None:
            return

        # Update current temperature from climate if no external sensor
        if not self._temperature_sensor:
            await self._async_update_current_temperature()
        # Also track changes to target temperature if user adjusts underlying climate
        attr_temp = new_state.attributes.get(ATTR_TEMPERATURE)
        if attr_temp is not None:
            try:
                new_temp = float(attr_temp)
                # If we recently set the low setpoint ourselves, skip updating
                # the internal target temperature.  Clear the flag so that
                # subsequent updates from users are processed normally.
                if self._ignore_next_target_update:
                    _LOGGER.debug(
                        "%s: Ignoring climate target update %.1f due to recent set_temperature",
                        self.name,
                        new_temp,
                    )
                    self._ignore_next_target_update = False
                else:
                    # Only update our internal target if the new temperature
                    # is strictly above the low setpoint.  This prevents
                    # overwriting the dry setpoint when the device is in
                    # cooling mode, but allows user‐initiated changes via
                    # the underlying climate entity to be picked up.
                    if new_temp > self._low_setpoint:
                        self._target_temp = new_temp
            except (ValueError, TypeError):
                pass
        # The service call that caused this event is still on the stack.
        # Remember that the AC reported something and let that call's loop
        # take another pass, instead of nesting a second command.
        if self._command_in_flight:
            self._state_changed_during_command = True
            return
        await self._async_control_loop()

    async def _async_update_current_temperature(self) -> None:
        """Update the cached current temperature from the appropriate sensor."""
        temp_state = None
        if self._temperature_sensor:
            temp_state = self.hass.states.get(self._temperature_sensor)
            if temp_state and temp_state.state not in (None, "unknown", "unavailable"):
                try:
                    self._current_temp = float(temp_state.state)
                    return
                except (ValueError, TypeError):
                    pass
        # Fallback to underlying climate's current_temperature attribute
        climate_state = self.hass.states.get(self._target_climate)
        if climate_state:
            try:
                temp = climate_state.attributes.get("current_temperature")
                if temp is not None:
                    self._current_temp = float(temp)
                    return
            except (ValueError, TypeError):
                pass
        # If nothing available, set to None
        self._current_temp = None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Handle requests to set a new target temperature (dry setpoint)."""
        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        try:
            temp = float(temperature)
        except (ValueError, TypeError):
            _LOGGER.warning("Invalid temperature supplied to Smart AC Controller: %s", temperature)
            return
        self._target_temp = temp
        _LOGGER.debug(
            "%s: User set target temperature to %.1f", self.name, self._target_temp
        )
        await self._async_control_loop()
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Handle requests to change HVAC mode."""
        # Turn off underlying climate if requested
        if hvac_mode == HVACMode.OFF:
            self._auto_cycle_active = False
            await self.hass.services.async_call(
                "climate",
                "set_hvac_mode",
                {
                    "entity_id": self._target_climate,
                    "hvac_mode": "off",
                },
                blocking=True,
            )
            self._hvac_mode = HVACMode.OFF
            self._state = None
            self.async_write_ha_state()
            return

        if hvac_mode == HVACMode.AUTO:
            self._auto_cycle_active = True
            self._hvac_mode = HVACMode.AUTO
            await self._set_cool_mode()
            await self._async_control_loop()
        elif hvac_mode == HVACMode.COOL:
            self._auto_cycle_active = False
            await self._set_cool_mode()
        elif hvac_mode == HVACMode.DRY:
            self._auto_cycle_active = False
            await self._set_dry_mode()
        elif hvac_mode == HVACMode.FAN_ONLY:
            self._auto_cycle_active = False
            await self._set_fan_mode()
        else:
            _LOGGER.warning("%s: Unsupported hvac_mode requested: %s", self.name, hvac_mode)
        self.async_write_ha_state()

    def _reported_mode(self) -> Optional[str]:
        """Return the underlying climate state, including unavailable."""
        device = self.hass.states.get(self._target_climate)
        if device is None:
            return None
        return device.state

    def _sync_state_from_device(self) -> None:
        """Set the cycle state from the mode the AC is actually in.

        The cycle used to keep the mode it last requested. If that request
        never landed (the AC was offline, or it came back in its previous
        mode), a hot room produced no further commands. Unavailable is left
        alone so a short dropout does not erase the cycle.
        """
        if self._command_in_flight:
            return
        mode = self._reported_mode()
        if mode in (None, "", "unknown", "unavailable"):
            return
        try:
            mapped = _DEVICE_MODE_TO_STATE[HVACMode(mode)]
        except (ValueError, KeyError):
            return
        if mapped == self._state:
            return
        _LOGGER.debug(
            "%s: AC reports %s, controller had %s",
            self.name,
            mode,
            self._state,
        )
        self._state = mapped

    def _repeat_too_soon(self, command: str) -> bool:
        """True when this auto-cycle command was just sent and the AC has not moved."""
        if not self._auto_cycle_active:
            return False
        previous = self._last_command.get(command)
        if previous is None:
            return False
        sent_at, previous_mode = previous
        if time.monotonic() - sent_at >= COMMAND_RETRY_SECONDS:
            return False
        return self._reported_mode() == previous_mode

    def _remember_command(self, command: str) -> None:
        """Record a command and the AC state it was sent against."""
        self._last_command[command] = (time.monotonic(), self._reported_mode())

    async def _async_call_climate(self, service: str, service_data: dict[str, Any]) -> None:
        """Call a climate service. A failure is logged and does not stick the in-flight flag."""
        self._command_in_flight = True
        try:
            await self.hass.services.async_call(
                "climate",
                service,
                service_data,
                blocking=True,
            )
        except Exception:
            _LOGGER.warning(
                "%s: Failed to call climate.%s for %s",
                self.name,
                service,
                self._target_climate,
                exc_info=True,
            )
            # Re-read the AC once this call returns. The mode we just stored
            # is only a request, and the request did not land.
            self._state_changed_during_command = True
        finally:
            self._command_in_flight = False

    async def _set_cool_mode(self) -> None:
        """Set underlying climate to cool mode with the low setpoint."""
        if self._repeat_too_soon("cool"):
            _LOGGER.debug("%s: Waiting before repeating COOL", self.name)
            return
        self._remember_command("cool")
        self._state = "cooling"
        self._hvac_mode = HVACMode.AUTO if self._auto_cycle_active else HVACMode.COOL
        # Arm this before the service call so any state change emitted during
        # the awaited call cannot overwrite the wrapper's dry target.
        self._ignore_next_target_update = True
        # Use set_temperature with hvac_mode to guarantee mode and setpoint
        await self._async_call_climate(
            "set_temperature",
            {
                "entity_id": self._target_climate,
                "temperature": self._low_setpoint,
                "hvac_mode": "cool",
            },
        )
        _LOGGER.debug(
            "%s: Switch to COOL mode; low setpoint %.1f", self.name, self._low_setpoint
        )

    async def _set_dry_mode(self) -> None:
        """Set underlying climate to dry mode with the target setpoint."""
        if self._repeat_too_soon("dry"):
            _LOGGER.debug("%s: Waiting before repeating DRY", self.name)
            return
        self._remember_command("dry")
        self._state = "drying"
        self._hvac_mode = HVACMode.AUTO if self._auto_cycle_active else HVACMode.DRY
        # Many climate integrations do not allow setting a target temperature
        # in dry mode.  Call set_hvac_mode alone to enter dry mode, and
        # avoid passing a temperature to prevent errors.  The current
        # target temperature is still tracked internally for state machine
        # thresholds.
        await self._async_call_climate(
            "set_hvac_mode",
            {
                "entity_id": self._target_climate,
                "hvac_mode": "dry",
            },
        )
        _LOGGER.debug(
            "%s: Switch to DRY mode; target setpoint %.1f", self.name, self._target_temp
        )

    async def _set_fan_mode(self) -> None:
        """Set underlying climate to fan only mode."""
        if self._repeat_too_soon("fan"):
            _LOGGER.debug("%s: Waiting before repeating FAN_ONLY", self.name)
            return
        self._remember_command("fan")
        self._state = "fan"
        self._hvac_mode = HVACMode.AUTO if self._auto_cycle_active else HVACMode.FAN_ONLY
        # Fan‑only mode should be activated via set_hvac_mode.  Do not set
        # temperature, as most integrations ignore it in fan mode.
        await self._async_call_climate(
            "set_hvac_mode",
            {
                "entity_id": self._target_climate,
                "hvac_mode": "fan_only",
            },
        )
        _LOGGER.debug("%s: Switch to FAN_ONLY mode", self.name)

    async def _apply_auto_cycle(self, high_threshold: float, low_threshold: float) -> None:
        """Switch mode based on the current cycle state and temperature."""
        if self._current_temp is None:
            return
        if self._state is None:
            await self._set_cool_mode()
        elif self._state == "cooling":
            # In cooling mode:
            # 1) If the temperature drops below the low threshold
            #    (dry setpoint − delta_fan), skip dry mode and go
            #    directly to fan‑only.  This handles overshoot situations
            #    where the AC cools further than needed.
            if self._current_temp <= low_threshold:
                await self._set_fan_mode()
            # 2) Otherwise if the temperature has reached the dry setpoint
            #    (but not below the low threshold), switch to dry mode.
            elif self._current_temp <= self._target_temp:
                await self._set_dry_mode()
        elif self._state == "drying":
            # In dry mode:
            # 1) If temperature drops below the low threshold, switch to
            #    fan only (continue cooling passively).
            if self._current_temp <= low_threshold:
                await self._set_fan_mode()
            # 2) If temperature rises above the high threshold, switch back
            #    to cool mode with the low setpoint to restart the cycle.
            elif self._current_temp >= high_threshold:
                await self._set_cool_mode()
        elif self._state == "fan":
            # In fan mode: if the temperature rises above the high threshold,
            # restart the cycle with cooling.  If the temperature rises
            # only to the dry setpoint (but not beyond), remain in fan mode
            # until the high threshold is crossed.
            if self._current_temp >= high_threshold:
                await self._set_cool_mode()

    async def _async_control_loop(self) -> None:
        """Evaluate current temperature and adjust underlying climate accordingly.

        Decisions follow the mode the AC is actually in, the current
        temperature, and the configured thresholds. A requested mode the AC
        did not take is requested again. Manual cool/dry/fan modes do not
        run this loop.
        """
        # Do nothing when the controller is off or current temperature unknown
        if self._hvac_mode == HVACMode.OFF:
            return

        # Only run automatic cycle when the wrapper is in AUTO mode.
        if not self._auto_cycle_active:
            return

        if self._current_temp is None:
            _LOGGER.debug("%s: No current temperature, skipping control", self.name)
            return
        # A second pass picks up a mode the AC reported while the first
        # command was still in flight (for example it came back from offline).
        for _ in range(2):
            self._sync_state_from_device()
            self._state_changed_during_command = False
            # High threshold returns to cooling from fan; low threshold
            # enters fan from cool or dry. Recomputed each pass so a target
            # change that arrived with the AC's state is included.
            high_threshold = self._target_temp + self._delta_cool
            low_threshold = self._target_temp - self._delta_fan
            await self._apply_auto_cycle(high_threshold, low_threshold)
            if not self._state_changed_during_command:
                break
        # After any mode change, write the new state to Home Assistant
        self.async_write_ha_state()
