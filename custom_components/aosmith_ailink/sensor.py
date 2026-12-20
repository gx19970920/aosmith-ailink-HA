"""Sensors for A. O. Smith AILink."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import AOSmithCoordinator
from .entity import AOSmithEntity
from .models import (
    BURNING_TIME_KEYS,
    DHW_CURRENT_TEMP_KEYS,
    DHW_FLOW_RATE_KEYS,
    DHW_TARGET_TEMP_KEYS,
    HEATING_OUTLET_TEMP_KEYS,
    HEATING_RETURN_TEMP_KEYS,
    HEATING_TARGET_TEMP_KEYS,
    as_float,
    co_status,
    fault_code,
    heating_pressure_bar,
    lookup,
)


@dataclass(frozen=True, kw_only=True)
class AOSmithSensorDescription(SensorEntityDescription):
    """Sensor description."""

    value_fn: Callable[[Mapping[str, Any]], Any]


SENSORS: tuple[AOSmithSensorDescription, ...] = (
    AOSmithSensorDescription(
        key="heating_water_pressure",
        translation_key="heating_water_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.BAR,
        value_fn=heating_pressure_bar,
    ),
    AOSmithSensorDescription(
        key="co_concentration",
        translation_key="co_concentration",
        icon="mdi:molecule-co",
        value_fn=co_status,
    ),
    AOSmithSensorDescription(
        key="heating_outlet_temperature",
        translation_key="heating_outlet_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda raw: as_float(lookup(raw, HEATING_OUTLET_TEMP_KEYS)),
    ),
    AOSmithSensorDescription(
        key="heating_return_temperature",
        translation_key="heating_return_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda raw: as_float(lookup(raw, HEATING_RETURN_TEMP_KEYS)),
    ),
    AOSmithSensorDescription(
        key="heating_target_temperature",
        translation_key="heating_target_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda raw: as_float(lookup(raw, HEATING_TARGET_TEMP_KEYS)),
    ),
    AOSmithSensorDescription(
        key="domestic_hot_water_current_temperature",
        translation_key="domestic_hot_water_current_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda raw: as_float(lookup(raw, DHW_CURRENT_TEMP_KEYS)),
    ),
    AOSmithSensorDescription(
        key="domestic_hot_water_target_temperature",
        translation_key="domestic_hot_water_target_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda raw: as_float(lookup(raw, DHW_TARGET_TEMP_KEYS)),
    ),
    AOSmithSensorDescription(
        key="domestic_hot_water_flow_rate",
        translation_key="domestic_hot_water_flow_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="L/min",
        icon="mdi:water-pump",
        value_fn=lambda raw: as_float(lookup(raw, DHW_FLOW_RATE_KEYS)),
    ),
    AOSmithSensorDescription(
        key="cumulative_burning_time",
        translation_key="cumulative_burning_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.DAYS,
        icon="mdi:fire",
        value_fn=lambda raw: as_float(lookup(raw, BURNING_TIME_KEYS)),
    ),
    AOSmithSensorDescription(
        key="fault_code",
        translation_key="fault_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:alert-circle-outline",
        value_fn=fault_code,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors."""

    coordinator: AOSmithCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AOSmithSensor(coordinator, device_id, description)
        for device_id in coordinator.data
        for description in SENSORS
    )


class AOSmithSensor(AOSmithEntity, SensorEntity):
    """A sensor backed by the normalized device payload."""

    entity_description: AOSmithSensorDescription

    def __init__(
        self,
        coordinator: AOSmithCoordinator,
        device_id: str,
        description: AOSmithSensorDescription,
    ) -> None:
        self.entity_description = description
        super().__init__(coordinator, device_id)

    @property
    def native_value(self) -> Any:
        """Return the sensor state."""

        if not self.device:
            return None
        return self.entity_description.value_fn(self.device.raw)
