"""Support for Nightscout binary sensors."""

from typing import override

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NightscoutConfigEntry, NightscoutPropertiesCoordinator
from .utils import get_path, is_zero_temp_basal

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NightscoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Nightscout binary sensors."""
    coordinator = entry.runtime_data.properties
    current_basal = get_path(coordinator.data, "basal.current")
    if not isinstance(current_basal, dict):
        return
    async_add_entities([NightscoutZeroTempBasalSensor(coordinator)])


class NightscoutZeroTempBasalSensor(
    CoordinatorEntity[NightscoutPropertiesCoordinator], BinarySensorEntity
):
    """Indicate whether Nightscout reports an active zero temporary basal."""

    _attr_has_entity_name = True
    _attr_translation_key = "basal_zero_temp"

    def __init__(self, coordinator: NightscoutPropertiesCoordinator) -> None:
        """Initialize the zero temporary basal sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_basal_zero_temp"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )

    @property
    @override
    def available(self) -> bool:
        """Return whether current basal data is available."""
        return super().available and isinstance(
            get_path(self.coordinator.data, "basal.current"), dict
        )

    @property
    @override
    def is_on(self) -> bool:
        """Return true only for an active zero-rate treatment."""
        return is_zero_temp_basal(self.coordinator.data)
