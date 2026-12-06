"""Constants used by the Smart AC Controller integration."""

DOMAIN = "smart_ac_controller"

# Configuration keys
CONF_TARGET_CLIMATE = "target_climate"
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_NAME = "name"
CONF_TARGET_TEMPERATURE = "target_temperature"
CONF_LOW_SETPOINT = "low_setpoint"
CONF_DELTA = "delta"
# New configuration keys for separate thresholds:
# `delta_fan` determines how many degrees below the dry setpoint the system
# must fall before switching from DRY to FAN_ONLY.
# `delta_cool` determines how many degrees above the dry setpoint the system
# must rise before switching from FAN_ONLY back to COOL.
CONF_DELTA_FAN = "delta_fan"
CONF_DELTA_COOL = "delta_cool"

# Defaults
DEFAULT_LOW_SETPOINT = 18.0
DEFAULT_TARGET_TEMPERATURE = 24.0
# The legacy default delta used when only a single delta is provided.
DEFAULT_DELTA = 2.0
# Default values for the fan and cool deltas when configured separately.
DEFAULT_DELTA_FAN = 2.0
DEFAULT_DELTA_COOL = 2.0

# Polling interval configuration.  By default the controller relies on state
# change events from the temperature sensor or climate device.  When a
# positive polling interval is supplied, the entity will periodically poll
# the current temperature at the specified interval (in seconds) and run
# the control loop.  This is useful when the underlying devices do not
# push state changes reliably.  Setting the interval to 0 disables
# polling entirely.
CONF_POLL_INTERVAL = "poll_interval"
# Default polling interval in seconds.  A value of 0 disables polling.
DEFAULT_POLL_INTERVAL = 0.0

# Unique ID configuration key.  When provided, this identifier is used as
# the entity's unique_id so that it can be managed via the UI.  While
# Home Assistant recommends that unique IDs are not configurable by users,
# exposing this option allows users to manage YAML-defined entities from
# the GUI if desired.
CONF_UNIQUE_ID = "unique_id"
