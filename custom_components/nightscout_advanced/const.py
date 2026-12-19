"""Constants for the Nightscout Advanced integration."""

from homeassistant.const import UnitOfBloodGlucoseConcentration

DOMAIN = "nightscout_advanced"

CONF_GLUCOSE_UNIT = "glucose_unit"
DEFAULT_GLUCOSE_UNIT = UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER

ATTR_DEVICE = "device"
ATTR_DELTA = "delta"
ATTR_DIRECTION = "direction"
