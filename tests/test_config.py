"""Configuration loading and validation tests."""

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

DOMAIN = "smart_ac_controller"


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


async def test_top_level_yaml_creates_entity(hass: HomeAssistant) -> None:
    """The documented top-level `smart_ac_controller:` YAML creates an entity."""
    _add_wrapped_climate(hass)
    assert await async_setup_component(
        hass,
        DOMAIN,
        {DOMAIN: [{"name": "Test AC", "target_climate": "climate.bedroom_ac"}]},
    )
    await hass.async_block_till_done()

    state = hass.states.get("climate.test_ac")
    assert state is not None
    assert state.attributes["temperature"] == 24.0  # default dry setpoint


async def test_top_level_yaml_options_applied(hass: HomeAssistant) -> None:
    """Options given in YAML reach the entity."""
    _add_wrapped_climate(hass)
    assert await async_setup_component(
        hass,
        DOMAIN,
        {
            DOMAIN: [
                {
                    "name": "Test AC",
                    "target_climate": "climate.bedroom_ac",
                    "target_temperature": 26,
                }
            ]
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get("climate.test_ac")
    assert state is not None
    assert state.attributes["temperature"] == 26.0


async def test_legacy_climate_platform_yaml(hass: HomeAssistant) -> None:
    """The older `climate: - platform:` form keeps working."""
    _add_wrapped_climate(hass)
    assert await async_setup_component(
        hass,
        "climate",
        {
            "climate": [
                {
                    "platform": DOMAIN,
                    DOMAIN: [
                        {"name": "Legacy AC", "target_climate": "climate.bedroom_ac"}
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get("climate.legacy_ac") is not None


async def test_invalid_config_is_rejected(hass: HomeAssistant) -> None:
    """A missing required option or a typo'd option fails validation."""
    _add_wrapped_climate(hass)

    # Missing target_climate.
    assert not await async_setup_component(
        hass, DOMAIN, {DOMAIN: [{"name": "No Target"}]}
    )
    # Unknown option (typo).
    assert not await async_setup_component(
        hass,
        DOMAIN,
        {
            DOMAIN: [
                {
                    "name": "Typo AC",
                    "target_climate": "climate.bedroom_ac",
                    "delta_fann": 2,
                }
            ]
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get("climate.no_target") is None
    assert hass.states.get("climate.typo_ac") is None
