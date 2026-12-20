"""Water heater entity for A. O. Smith wall-hung boiler domestic hot water."""

from __future__ import annotations

from typing import Any

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_WHOLE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    QUICK_WASH_MODES,
    QUICK_WASH_MODE_TO_VALUE,
)
from .coordinator import AOSmithCoordinator
from .entity import AOSmithEntity
from .models import (
    DHW_CURRENT_TEMP_KEYS,
    DHW_MAX_TEMP_KEYS,
    DHW_MIN_TEMP_KEYS,
    DHW_TARGET_TEMP_KEYS,
    QUICK_WASH_STATE_KEYS,
    as_float,
    device_type,
    lookup,
    product_type,
    quick_wash_mode,
)

DOMESTIC_HOT_WATER_DESCRIPTION = EntityDescription(
    key="domestic_hot_water",
    translation_key="domestic_hot_water",
)

FALLBACK_MIN_TEMP = 35.0
FALLBACK_MAX_TEMP = 60.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up domestic hot water entities."""

    coordinator: AOSmithCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AOSmithWaterHeater(coordinator, device_id)
        for device_id in coordinator.data
    )


class AOSmithWaterHeater(AOSmithEntity, WaterHeaterEntity):
    """Native Home Assistant water heater entity for domestic hot water."""

    entity_description = DOMESTIC_HOT_WATER_DESCRIPTION
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_WHOLE
    _attr_target_temperature_step = 1.0
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
    )
    _attr_operation_list = list(QUICK_WASH_MODES)

    @property
    def min_temp(self) -> float:
        """Return minimum target hot-water temperature."""

        if not self.device:
            return FALLBACK_MIN_TEMP
        return as_float(lookup(self.device.raw, DHW_MIN_TEMP_KEYS)) or FALLBACK_MIN_TEMP

    @property
    def max_temp(self) -> float:
        """Return maximum target hot-water temperature."""

        if not self.device:
            return FALLBACK_MAX_TEMP
        return as_float(lookup(self.device.raw, DHW_MAX_TEMP_KEYS)) or FALLBACK_MAX_TEMP

    @property
    def current_temperature(self) -> float | None:
        """Return current domestic hot-water temperature."""

        if not self.device:
            return None
        return as_float(lookup(self.device.raw, DHW_CURRENT_TEMP_KEYS))

    @property
    def target_temperature(self) -> float | None:
        """Return target domestic hot-water temperature."""

        if not self.device:
            return None
        return as_float(lookup(self.device.raw, DHW_TARGET_TEMP_KEYS))

    @property
    def current_operation(self) -> str | None:
        """Return current zero-cold-water / quick-wash operation mode."""

        if not self.device:
            return None
        return quick_wash_mode(self.device.raw)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set domestic hot-water target temperature."""

        if ATTR_TEMPERATURE not in kwargs:
            return
        temperature = int(round(float(kwargs[ATTR_TEMPERATURE])))
        raw = self.device.raw if self.device else {}
        await self.coordinator.client.async_set_water_temperature(
            self.device_id,
            temperature,
            product_type=product_type(raw),
            device_type=device_type(raw),
        )
        self.coordinator.async_update_device_fields(
            self.device_id,
            DHW_TARGET_TEMP_KEYS,
            temperature,
            fallback_key="waterTEMP",
        )
        self.coordinator.async_schedule_refresh()

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Set quick-wash cruise mode ('off', 'one_key', '24h')."""

        if operation_mode not in QUICK_WASH_MODE_TO_VALUE:
            raise HomeAssistantError(f"Unsupported operation mode: {operation_mode}")
        raw = self.device.raw if self.device else {}
        await self.coordinator.client.async_set_quick_wash_mode(
            self.device_id,
            operation_mode,
            product_type=product_type(raw),
            device_type=device_type(raw),
        )
        self.coordinator.async_update_device_fields(
            self.device_id,
            QUICK_WASH_STATE_KEYS,
            QUICK_WASH_MODE_TO_VALUE[operation_mode],
            fallback_key="preWork",
        )
        self.coordinator.async_schedule_refresh()
