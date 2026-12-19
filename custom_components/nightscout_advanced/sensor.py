"""Support for Nightscout sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any, override

from py_nightscout.models import SGV, ServerStatus

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DATE,
    CONF_URL,
    EntityCategory,
    UnitOfBloodGlucoseConcentration,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_DELTA,
    ATTR_DEVICE,
    ATTR_DIRECTION,
    CONF_GLUCOSE_UNIT,
    DEFAULT_GLUCOSE_UNIT,
    DOMAIN,
)
from .coordinator import (
    NightscoutConfigEntry,
    NightscoutDeviceStatusCoordinator,
    NightscoutGlucoseCoordinator,
    NightscoutProfileCoordinator,
    NightscoutPropertiesCoordinator,
    NightscoutStatusCoordinator,
)
from .utils import (
    first_path_value,
    glucose_value,
    nightscout_datetime,
    prediction_sensor_value,
    profile_schedule_value,
    suggested_basal_value,
)

# Coordinator is used to centralize the data updates
PARALLEL_UPDATES = 0

DEFAULT_NAME = "Blood Glucose"

TREND_ICONS = {
    "Flat": "mdi:arrow-right",
    "SingleDown": "mdi:arrow-down",
    "FortyFiveDown": "mdi:arrow-bottom-right",
    "DoubleDown": "mdi:chevron-triple-down",
    "SingleUp": "mdi:arrow-up",
    "FortyFiveUp": "mdi:arrow-top-right",
    "DoubleUp": "mdi:chevron-triple-up",
}

# Nightscout trend directions, see lib/plugins/direction.js
TRENDS = {
    "TripleUp": "rising_very_quickly",
    "DoubleUp": "rising_quickly",
    "SingleUp": "rising",
    "FortyFiveUp": "rising_slightly",
    "Flat": "steady",
    "FortyFiveDown": "falling_slightly",
    "SingleDown": "falling",
    "DoubleDown": "falling_quickly",
    "TripleDown": "falling_very_quickly",
    "NOT COMPUTABLE": "not_computable",
    "RATE OUT OF RANGE": "rate_out_of_range",
}


@dataclass(frozen=True, kw_only=True)
class NightscoutGlucoseSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor based on the latest glucose reading."""

    value_fn: Callable[[SGV], StateType | datetime]


@dataclass(frozen=True, kw_only=True)
class NightscoutDeviceStatusSensorEntityDescription(SensorEntityDescription):
    """Describe a value from APS device status or its profile fallback."""

    value_fn: Callable[[dict[str, Any] | None, list[dict[str, Any]] | None], StateType]
    glucose: bool = False


@dataclass(frozen=True, kw_only=True)
class NightscoutProfileSensorEntityDescription(SensorEntityDescription):
    """Describe a scheduled value from the active Nightscout profile."""

    schedule_name: str


@dataclass(frozen=True, kw_only=True)
class NightscoutThresholdSensorEntityDescription(SensorEntityDescription):
    """Describe a configured Nightscout glucose range or target."""

    value_fn: Callable[[dict[str, Any]], float | None]


GLUCOSE_SENSORS: tuple[NightscoutGlucoseSensorEntityDescription, ...] = (
    NightscoutGlucoseSensorEntityDescription(
        key="bg_trend",
        translation_key="bg_trend",
        device_class=SensorDeviceClass.ENUM,
        options=list(TRENDS.values()),
        value_fn=lambda value: TRENDS.get(value.direction),
    ),
    NightscoutGlucoseSensorEntityDescription(
        key="bg_last_reading",
        translation_key="bg_last_reading",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda value: nightscout_datetime(value.date),
    ),
)

# Nightscout always reports thresholds in mg/dL, even on mmol/L sites
DEVICE_STATUS_SENSORS: tuple[NightscoutDeviceStatusSensorEntityDescription, ...] = (
    NightscoutDeviceStatusSensorEntityDescription(
        key="iob",
        translation_key="iob",
        native_unit_of_measurement="U",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda status, profiles: first_path_value(
            status,
            "openaps.enacted.IOB",
            "openaps.suggested.IOB",
            "openaps.iob.iob",
        ),
    ),
    NightscoutDeviceStatusSensorEntityDescription(
        key="cob",
        translation_key="cob",
        native_unit_of_measurement="g",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda status, profiles: first_path_value(
            status, "openaps.enacted.COB", "openaps.suggested.COB"
        ),
    ),
    NightscoutDeviceStatusSensorEntityDescription(
        key="profile_basal_pump",
        translation_key="profile_basal_pump",
        native_unit_of_measurement="U/h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda status, profiles: first_path_value(
            status, "pump.extended.BaseBasalRate"
        ),
    ),
    NightscoutDeviceStatusSensorEntityDescription(
        key="adjusted_isf",
        translation_key="adjusted_isf",
        native_unit_of_measurement="mg/dL/U",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda status, profiles: first_path_value(
            status,
            "openaps.enacted.variable_sens",
            "openaps.suggested.variable_sens",
        ),
    ),
    NightscoutDeviceStatusSensorEntityDescription(
        key="bg_predicted",
        translation_key="bg_predicted",
        device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
        state_class=SensorStateClass.MEASUREMENT,
        glucose=True,
        value_fn=lambda status, profiles: first_path_value(
            status,
            "openaps.enacted.eventualBG",
            "openaps.suggested.eventualBG",
        ),
    ),
    *(
        NightscoutDeviceStatusSensorEntityDescription(
            key=f"bg_predicted_{minutes}min",
            translation_key=f"bg_predicted_{minutes}min",
            device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
            state_class=SensorStateClass.MEASUREMENT,
            glucose=True,
            value_fn=partial(prediction_sensor_value, minutes=minutes),
        )
        for minutes in (15, 30, 60, 120)
    ),
    *(
        NightscoutDeviceStatusSensorEntityDescription(
            key=f"bg_predicted_dev_{minutes}min",
            translation_key=f"bg_predicted_dev_{minutes}min",
            device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
            state_class=SensorStateClass.MEASUREMENT,
            glucose=True,
            value_fn=partial(prediction_sensor_value, minutes=minutes, deviation=True),
        )
        for minutes in (15, 30, 60, 120)
    ),
    NightscoutDeviceStatusSensorEntityDescription(
        key="smb_enacted",
        translation_key="smb_enacted",
        native_unit_of_measurement="U",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda status, profiles: first_path_value(
            status, "openaps.enacted.smb"
        ),
    ),
)


@dataclass(frozen=True, kw_only=True)
class NightscoutPropertiesSensorEntityDescription(SensorEntityDescription):
    """Describe a calculated Nightscout property."""

    value_fn: Callable[[dict[str, Any] | None], StateType]
    glucose: bool = False


PROPERTIES_SENSORS: tuple[NightscoutPropertiesSensorEntityDescription, ...] = (
    NightscoutPropertiesSensorEntityDescription(
        key="bg_delta",
        translation_key="bg_delta",
        device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
        state_class=SensorStateClass.MEASUREMENT,
        glucose=True,
        value_fn=lambda properties: first_path_value(properties, "delta.absolute"),
    ),
    NightscoutPropertiesSensorEntityDescription(
        key="basal_suggested",
        translation_key="basal_suggested",
        native_unit_of_measurement="U/h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=suggested_basal_value,
    ),
    NightscoutPropertiesSensorEntityDescription(
        key="basal_effective",
        translation_key="basal_effective",
        native_unit_of_measurement="U/h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda properties: first_path_value(
            properties, "basal.current.totalbasal"
        ),
    ),
)

PROFILE_SENSORS: tuple[NightscoutProfileSensorEntityDescription, ...] = (
    NightscoutProfileSensorEntityDescription(
        key="profile_basal_scheduled",
        translation_key="profile_basal_scheduled",
        native_unit_of_measurement="U/h",
        state_class=SensorStateClass.MEASUREMENT,
        schedule_name="basal",
    ),
    NightscoutProfileSensorEntityDescription(
        key="profile_carb_ratio",
        translation_key="profile_carb_ratio",
        native_unit_of_measurement="g/U",
        state_class=SensorStateClass.MEASUREMENT,
        schedule_name="carbratio",
    ),
)

THRESHOLD_SENSORS: tuple[NightscoutThresholdSensorEntityDescription, ...] = (
    NightscoutThresholdSensorEntityDescription(
        key="bg_target_high",
        translation_key="bg_target_high",
        device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
        native_unit_of_measurement=UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda thresholds: thresholds.get("bgTargetTop"),
    ),
    NightscoutThresholdSensorEntityDescription(
        key="bg_target_low",
        translation_key="bg_target_low",
        device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
        native_unit_of_measurement=UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda thresholds: thresholds.get("bgTargetBottom"),
    ),
    NightscoutThresholdSensorEntityDescription(
        key="bg_target",
        translation_key="bg_target",
        device_class=SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION,
        native_unit_of_measurement=UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda thresholds: (
            (thresholds["bgTargetTop"] + thresholds["bgTargetBottom"]) / 2
            if "bgTargetTop" in thresholds and "bgTargetBottom" in thresholds
            else None
        ),
    ),
)


def _get_thresholds(status: ServerStatus) -> dict[str, Any] | None:
    """Return the thresholds from the server status settings."""
    thresholds: dict[str, Any] | None = (status.settings or {}).get("thresholds")
    return thresholds


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NightscoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Glucose Sensor."""
    glucose_coordinator = entry.runtime_data.glucose
    status_coordinator = entry.runtime_data.status
    device_status_coordinator = entry.runtime_data.device_status
    profile_coordinator = entry.runtime_data.profile
    properties_coordinator = entry.runtime_data.properties
    entities: list[SensorEntity] = [NightscoutSensor(glucose_coordinator)]
    entities.extend(
        NightscoutGlucoseSensor(glucose_coordinator, description)
        for description in GLUCOSE_SENSORS
    )
    if _get_thresholds(status_coordinator.data) is not None:
        entities.extend(
            NightscoutThresholdSensor(status_coordinator, description)
            for description in THRESHOLD_SENSORS
        )
    entities.extend(
        NightscoutPropertiesSensor(
            properties_coordinator, glucose_coordinator, description
        )
        for description in PROPERTIES_SENSORS
        if description.value_fn(properties_coordinator.data) is not None
    )
    entities.extend(
        NightscoutDeviceStatusSensor(
            device_status_coordinator, profile_coordinator, description
        )
        for description in DEVICE_STATUS_SENSORS
        if description.value_fn(
            device_status_coordinator.data, profile_coordinator.data
        )
        is not None
    )
    entities.extend(
        NightscoutProfileSensor(profile_coordinator, description)
        for description in PROFILE_SENSORS
        if profile_schedule_value(profile_coordinator.data, description.schedule_name)
        is not None
    )
    async_add_entities(entities)


class NightscoutSensor(CoordinatorEntity[NightscoutGlucoseCoordinator], SensorEntity):
    """Implementation of a Nightscout sensor."""

    _attr_device_class = SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "bg"

    def __init__(self, coordinator: NightscoutGlucoseCoordinator) -> None:
        """Initialize the Nightscout sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = entry.unique_id or f"{entry.entry_id}_bg"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._glucose_unit = _configured_glucose_unit(entry)
        self._attr_native_unit_of_measurement = self._glucose_unit
        self._attr_suggested_display_precision = (
            0
            if self._glucose_unit
            == UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER
            else 2
        )

    @property
    @override
    def available(self) -> bool:
        """Return if a glucose reading is available."""
        return super().available and self.coordinator.data is not None

    @property
    @override
    def native_value(self) -> float | None:
        """Return the latest glucose value."""
        reading = self.coordinator.data
        return glucose_value(reading.sgv, self._glucose_unit) if reading else None

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the attributes of the latest glucose reading."""
        reading = self.coordinator.data
        return (
            {
                ATTR_DEVICE: reading.device,
                ATTR_DATE: reading.date,
                ATTR_DELTA: glucose_value(reading.delta, self._glucose_unit),
                ATTR_DIRECTION: reading.direction,
            }
            if reading
            else None
        )

    @property
    @override
    def icon(self) -> str:
        """Return an icon matching the trend direction."""
        reading = self.coordinator.data
        if reading is None:
            return "mdi:cloud-question"
        return TREND_ICONS.get(reading.direction, "mdi:cloud-question")


class NightscoutGlucoseSensor(
    CoordinatorEntity[NightscoutGlucoseCoordinator], SensorEntity
):
    """A value of the latest glucose reading."""

    _attr_has_entity_name = True
    entity_description: NightscoutGlucoseSensorEntityDescription

    def __init__(
        self,
        coordinator: NightscoutGlucoseCoordinator,
        description: NightscoutGlucoseSensorEntityDescription,
    ) -> None:
        """Initialize the glucose reading sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._glucose_unit = _configured_glucose_unit(entry)
        if description.device_class is SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION:
            self._attr_native_unit_of_measurement = self._glucose_unit
            self._attr_suggested_display_precision = (
                0
                if self._glucose_unit
                == UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER
                else 2
            )
        else:
            self._attr_suggested_display_precision = 2

    @property
    @override
    def available(self) -> bool:
        """Return if a glucose reading is available."""
        return super().available and self.coordinator.data is not None

    @property
    @override
    def native_value(self) -> StateType | datetime:
        """Return the value of the latest glucose reading."""
        reading = self.coordinator.data
        value = self.entity_description.value_fn(reading) if reading else None
        if (
            value is not None
            and self.entity_description.device_class
            is SensorDeviceClass.BLOOD_GLUCOSE_CONCENTRATION
            and isinstance(value, (int, float))
        ):
            return glucose_value(value, self._glucose_unit)
        return value


class NightscoutThresholdSensor(
    CoordinatorEntity[NightscoutStatusCoordinator], SensorEntity
):
    """A glucose threshold configured on the Nightscout server."""

    _attr_has_entity_name = True
    entity_description: NightscoutThresholdSensorEntityDescription

    def __init__(
        self,
        coordinator: NightscoutStatusCoordinator,
        description: NightscoutThresholdSensorEntityDescription,
    ) -> None:
        """Initialize the threshold sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._glucose_unit = _configured_glucose_unit(entry)
        self._attr_native_unit_of_measurement = self._glucose_unit
        self._attr_suggested_display_precision = (
            0
            if self._glucose_unit
            == UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER
            else 2
        )

    @property
    @override
    def native_value(self) -> float | None:
        """Return the threshold value."""
        thresholds = _get_thresholds(self.coordinator.data) or {}
        value = self.entity_description.value_fn(thresholds)
        return glucose_value(value, self._glucose_unit)


class NightscoutDeviceStatusSensor(
    CoordinatorEntity[NightscoutDeviceStatusCoordinator], SensorEntity
):
    """A value from the latest APS device status."""

    _attr_has_entity_name = True
    entity_description: NightscoutDeviceStatusSensorEntityDescription

    def __init__(
        self,
        coordinator: NightscoutDeviceStatusCoordinator,
        profile_coordinator: NightscoutProfileCoordinator,
        description: NightscoutDeviceStatusSensorEntityDescription,
    ) -> None:
        """Initialize an APS device-status sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self.profile_coordinator = profile_coordinator
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._glucose_unit = _configured_glucose_unit(entry)
        if description.glucose:
            self._attr_native_unit_of_measurement = self._glucose_unit
        elif description.key == "adjusted_isf":
            self._attr_native_unit_of_measurement = (
                "mg/dL/U"
                if self._glucose_unit
                == UnitOfBloodGlucoseConcentration.MILLIGRAMS_PER_DECILITER
                else "mmol/L/U"
            )
        self._attr_suggested_display_precision = 2

    @property
    @override
    def available(self) -> bool:
        """Return whether a value is available in device status or profiles."""
        return super().available and self.native_value is not None

    @property
    @override
    def native_value(self) -> StateType:
        """Return the latest device-status value."""
        value = self.entity_description.value_fn(
            self.coordinator.data, self.profile_coordinator.data
        )
        if value is not None and self.entity_description.glucose:
            numeric_value = value if isinstance(value, (int, float)) else float(value)
            return glucose_value(numeric_value, self._glucose_unit)
        if (
            value is not None
            and self.entity_description.key == "adjusted_isf"
            and self._glucose_unit
            == UnitOfBloodGlucoseConcentration.MILLIMOLE_PER_LITER
        ):
            return float(value) / 18.0
        return value


class NightscoutPropertiesSensor(
    CoordinatorEntity[NightscoutPropertiesCoordinator], SensorEntity
):
    """A calculated Nightscout property."""

    _attr_has_entity_name = True
    entity_description: NightscoutPropertiesSensorEntityDescription

    def __init__(
        self,
        coordinator: NightscoutPropertiesCoordinator,
        glucose_coordinator: NightscoutGlucoseCoordinator,
        description: NightscoutPropertiesSensorEntityDescription,
    ) -> None:
        """Initialize a calculated property sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self.glucose_coordinator = glucose_coordinator
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._glucose_unit = _configured_glucose_unit(entry)
        if description.glucose:
            self._attr_native_unit_of_measurement = self._glucose_unit
        self._attr_suggested_display_precision = 2

    @override
    async def async_added_to_hass(self) -> None:
        """Listen to both property and glucose coordinator updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.glucose_coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @property
    @override
    def available(self) -> bool:
        """Return if a current glucose reading and delta are available."""
        return (
            super().available
            and self.native_value is not None
            and (
                not self.entity_description.glucose
                or self.glucose_coordinator.data is not None
            )
        )

    @property
    @override
    def native_value(self) -> StateType:
        """Return the calculated property."""
        value = self.entity_description.value_fn(self.coordinator.data)
        if value is not None and self.entity_description.glucose:
            return glucose_value(float(value), self._glucose_unit)
        return value


class NightscoutProfileSensor(
    CoordinatorEntity[NightscoutProfileCoordinator], SensorEntity
):
    """A time-specific value from the Nightscout profile."""

    _attr_has_entity_name = True
    entity_description: NightscoutProfileSensorEntityDescription

    def __init__(
        self,
        coordinator: NightscoutProfileCoordinator,
        description: NightscoutProfileSensorEntityDescription,
    ) -> None:
        """Initialize a profile sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_URL])}
        )
        self._attr_suggested_display_precision = 2

    @property
    @override
    def available(self) -> bool:
        """Return whether a profile schedule value is available."""
        return super().available and self.native_value is not None

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current profile schedule value."""
        return profile_schedule_value(
            self.coordinator.data, self.entity_description.schedule_name
        )


def _configured_glucose_unit(
    entry: NightscoutConfigEntry,
) -> UnitOfBloodGlucoseConcentration:
    """Return the configured glucose unit for a config entry."""
    return UnitOfBloodGlucoseConcentration(
        entry.data.get(CONF_GLUCOSE_UNIT, DEFAULT_GLUCOSE_UNIT)
    )
