"""The auto cycle follows the mode the AC actually reports."""

import time

from homeassistant.components.climate import HVACMode
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event

from custom_components.smart_ac_controller.climate import (
    COMMAND_RETRY_SECONDS,
    SmartACClimate,
)

AC = "climate.bedroom_ac"
SENSOR = "sensor.room_temp"
AC_ATTRS = {"hvac_modes": ["off", "cool", "dry", "fan_only"]}


def _register_services(
    hass: HomeAssistant, calls: list, *, apply: bool = False, fail: bool = False
) -> None:
    """Record climate service calls. Optionally apply them, or raise."""

    async def handler(call: ServiceCall) -> None:
        calls.append(call)
        if fail:
            raise HomeAssistantError("ac unavailable")
        if apply:
            hass.states.async_set(AC, call.data["hvac_mode"], AC_ATTRS)

    hass.services.async_register("climate", "set_temperature", handler)
    hass.services.async_register("climate", "set_hvac_mode", handler)


def _entity(hass: HomeAssistant) -> SmartACClimate:
    entity = SmartACClimate(
        hass,
        "Test AC",
        AC,
        SENSOR,
        27.0,
        18.0,
        2.0,
        1.0,
        0,
        "test-ac",
        restore_target=False,
    )
    entity.async_write_ha_state = lambda: None
    async_track_state_change_event(hass, [AC], entity._handle_climate_change)
    async_track_state_change_event(hass, [SENSOR], entity._handle_temperature_change)
    return entity


def _enable_auto(entity: SmartACClimate, *, temp: float, target: float, state: str | None) -> None:
    entity._auto_cycle_active = True
    entity._hvac_mode = HVACMode.AUTO
    entity._current_temp = temp
    entity._target_temp = target
    entity._low_setpoint = 18.0
    entity._delta_fan = 2.0
    entity._delta_cool = 1.0
    entity._state = state


def _cool_calls(calls: list) -> list[ServiceCall]:
    return [call for call in calls if call.service == "set_temperature"]


async def test_hot_room_retries_cool_when_controller_thinks_it_is_already_cooling(
    hass: HomeAssistant,
) -> None:
    """A latched cooling state must not hide an AC that is still in fan only.

    This is the overnight failure: the controller had requested cool, kept
    _state == cooling, and then ignored a room above the back-to-cool
    threshold because it believed the AC was already cooling.
    """
    calls: list[ServiceCall] = []
    _register_services(hass, calls)
    hass.states.async_set(SENSOR, "28.6")
    hass.states.async_set(AC, "cool", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=28.6, target=27.0, state="cooling")

    hass.states.async_set(AC, "fan_only", AC_ATTRS)
    await hass.async_block_till_done()

    assert len(_cool_calls(calls)) == 1
    call = _cool_calls(calls)[0]
    assert call.data["entity_id"] == AC
    assert call.data["hvac_mode"] == "cool"
    assert call.data["temperature"] == 18.0
    assert entity._command_in_flight is False


async def test_coming_back_online_in_fan_retries_immediately(hass: HomeAssistant) -> None:
    """A cool command sent while the AC is offline is repeated when it returns in fan."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls)
    hass.states.async_set(SENSOR, "29.0")
    hass.states.async_set(AC, "cool", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=29.0, target=27.0, state="fan")

    hass.states.async_set(AC, "unavailable")
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 1

    hass.states.async_set(AC, "fan_only", AC_ATTRS)
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 2


async def test_same_mode_is_not_retried_until_the_wait_elapses(hass: HomeAssistant) -> None:
    """Temperature noise must not hammer cool while the AC is still in fan only."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls)
    hass.states.async_set(SENSOR, "29.0")
    hass.states.async_set(AC, "fan_only", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=29.0, target=27.0, state="cooling")

    hass.states.async_set(SENSOR, "29.1")
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 1

    hass.states.async_set(SENSOR, "29.2")
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 1
    assert entity._state == "fan"

    sent_at, mode = entity._last_command["cool"]
    entity._last_command["cool"] = (sent_at - COMMAND_RETRY_SECONDS - 1, mode)
    hass.states.async_set(SENSOR, "29.4")
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 2


async def test_fan_holds_until_back_to_cool_delta(hass: HomeAssistant) -> None:
    """Above the dry setpoint but inside the back-to-cool delta stays in fan."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls)
    hass.states.async_set(SENSOR, "28.4")
    hass.states.async_set(AC, "fan_only", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=28.4, target=28.0, state="cooling")

    await entity._async_control_loop()

    assert calls == []
    assert entity._state == "fan"


async def test_already_cooling_and_still_hot_does_not_send(hass: HomeAssistant) -> None:
    """No extra cool command when the AC reports that it is already cooling."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls)
    hass.states.async_set(SENSOR, "30.0")
    hass.states.async_set(AC, "cool", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=30.0, target=27.0, state="cooling")

    await entity._async_control_loop()

    assert calls == []
    assert entity._state == "cooling"


async def test_failed_cool_command_clears_in_flight_and_can_retry(hass: HomeAssistant) -> None:
    """A service error must not leave the controller stuck or mid-command."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls, fail=True)
    hass.states.async_set(SENSOR, "29.0")
    hass.states.async_set(AC, "fan_only", AC_ATTRS)
    entity = _entity(hass)
    _enable_auto(entity, temp=29.0, target=27.0, state="cooling")

    await entity._async_control_loop()

    assert len(calls) == 1
    assert entity._command_in_flight is False
    assert entity._state == "fan"

    sent_at, mode = entity._last_command["cool"]
    entity._last_command["cool"] = (time.monotonic() - COMMAND_RETRY_SECONDS - 1, mode)

    async def succeed(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("climate", "set_temperature", succeed)
    calls.clear()
    hass.states.async_set(SENSOR, "29.5")
    await hass.async_block_till_done()
    assert len(_cool_calls(calls)) == 1


async def test_cool_hands_off_to_dry_when_room_is_already_at_target(
    hass: HomeAssistant,
) -> None:
    """Reaching cool while the room is already at the dry setpoint switches to dry."""
    calls: list[ServiceCall] = []
    _register_services(hass, calls, apply=True)
    hass.states.async_set(SENSOR, "26.0")
    hass.states.async_set(AC, "off")
    entity = _entity(hass)
    _enable_auto(entity, temp=26.0, target=27.0, state=None)

    await entity._async_control_loop()
    await hass.async_block_till_done()

    assert [call.service for call in calls] == ["set_temperature", "set_hvac_mode"]
    assert calls[0].data["hvac_mode"] == "cool"
    assert calls[1].data["hvac_mode"] == "dry"
    assert entity._state == "drying"
