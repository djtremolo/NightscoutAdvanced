"""Constants for the Nightscout Extended integration."""

from homeassistant.const import UnitOfBloodGlucoseConcentration

DOMAIN = "nightscout_extended"

CONF_GLUCOSE_UNIT = "glucose_unit"
DEFAULT_GLUCOSE_UNIT = UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER

ATTR_DEVICE = "device"
ATTR_DELTA = "delta"
ATTR_DIRECTION = "direction"
