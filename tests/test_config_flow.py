"""Config flow, options flow and config entry lifecycle tests."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "smart_ac_controller"
CLIMATE_ID = "climate.test_ac"

USER_INPUT = {
    "name": "Test AC",
    "target_climate": "climate.bedroom_ac",
    "target_temperature": 25.0,
    "low_setpoint": 19.0,
    "delta_fan": 1.5,
    "delta_cool": 3.0,
    "poll_interval": 0,
}


def _add_wrapped_climate(hass: HomeAssistant) -> None:
    hass.states.async_set(
        "climate.bedroom_ac",
        "cool",
        {
            "hvac_modes": ["off", "cool", "dry", "fan_only"],
            "current_temperature": 25,
            "supported_features": 1,
        },
    )


async def _start_user_flow(hass: HomeAssistant, user_input: dict):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )


async def _setup_entry(hass: HomeAssistant, **data) -> MockConfigEntry:
    _add_wrapped_climate(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test AC",
        unique_id="climate.bedroom_ac",
        data={**USER_INPUT, **data},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """Submitting the form creates an entry and the entity."""
    _add_wrapped_climate(hass)
    result = await _start_user_flow(hass, USER_INPUT)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test AC"
    assert result["data"]["target_climate"] == "climate.bedroom_ac"
    assert result["data"]["low_setpoint"] == 19.0
    assert result["data"]["temperature_sensor"] is None
    assert hass.states.get(CLIMATE_ID) is not None


async def test_duplicate_target_climate_aborts(hass: HomeAssistant) -> None:
    """A second controller for the same climate entity is rejected."""
    _add_wrapped_climate(hass)
    first = await _start_user_flow(hass, USER_INPUT)
    assert first["type"] is FlowResultType.CREATE_ENTRY

    second = await _start_user_flow(hass, {**USER_INPUT, "name": "Other"})
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "already_configured"


async def test_low_setpoint_must_be_below_target(hass: HomeAssistant) -> None:
    """Equal or higher low setpoint shows a form error and creates nothing."""
    _add_wrapped_climate(hass)
    result = await _start_user_flow(hass, {**USER_INPUT, "low_setpoint": 25.0})
    for low in (26.0, 25.0):
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": "low_setpoint_not_below_target"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, "low_setpoint": low}
        )
    assert result["type"] is FlowResultType.FORM
    assert not hass.config_entries.async_entries(DOMAIN)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_setup_entry_creates_entity_and_unload(hass: HomeAssistant) -> None:
    """A loaded entry creates the entity with its settings; unload removes it."""
    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED

    state = hass.states.get(CLIMATE_ID)
    assert state is not None
    assert state.attributes["temperature"] == 25.0

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(CLIMATE_ID).state == "unavailable"


async def test_options_flow_updates_settings(hass: HomeAssistant) -> None:
    """Changed options reload the entry and reach the entity."""
    entry = await _setup_entry(hass)
    entity = hass.data["climate"].get_entity(CLIMATE_ID)
    assert entity._delta_cool == 3.0

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert "target_climate" not in result["data_schema"].schema

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Test AC",
            "target_temperature": 27.0,
            "low_setpoint": 20.0,
            "delta_fan": 1.0,
            "delta_cool": 4.0,
            "poll_interval": 0,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.state is ConfigEntryState.LOADED

    entity = hass.data["climate"].get_entity(CLIMATE_ID)
    assert entity._low_setpoint == 20.0
    assert entity._delta_fan == 1.0
    assert entity._delta_cool == 4.0
    assert hass.states.get(CLIMATE_ID).attributes["temperature"] == 27.0


async def test_options_flow_validates_and_clears_sensor(hass: HomeAssistant) -> None:
    """Options reject bad setpoints and can remove the optional sensor."""
    entry = await _setup_entry(hass, temperature_sensor="sensor.room_temp")
    options = {
        "name": "Test AC",
        "target_temperature": 25.0,
        "low_setpoint": 19.0,
        "delta_fan": 1.5,
        "delta_cool": 3.0,
        "poll_interval": 0,
    }

    result = await hass.config_entries.options.async_init(entry.entry_id)
    bad = await hass.config_entries.options.async_configure(
        result["flow_id"], {**options, "low_setpoint": 25.0}
    )
    assert bad["type"] is FlowResultType.FORM
    assert bad["errors"] == {"base": "low_setpoint_not_below_target"}

    good = await hass.config_entries.options.async_configure(
        result["flow_id"], options
    )
    await hass.async_block_till_done()
    assert good["type"] is FlowResultType.CREATE_ENTRY
    entity = hass.data["climate"].get_entity(CLIMATE_ID)
    assert entity._temperature_sensor is None
