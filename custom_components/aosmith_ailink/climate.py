"""Climate entity for A. O. Smith wall-hung boiler space heating."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityDescription,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import AOSmithCoordinator
from .entity import AOSmithEntity
from .models import (
    HEATING_CURRENT_TEMP_KEYS,
    HEATING_MAX_TEMP_KEYS,
    HEATING_MIN_TEMP_KEYS,
    HEATING_STATE_KEYS,
    HEATING_TARGET_TEMP_KEYS,
    as_float,
    device_type,
    heating_enabled,
    is_burning,
    lookup,
    product_type,
)

SPACE_HEATING_DESCRIPTION = ClimateEntityDescription(
    key="space_heating",
    translation_key="space_heating",
)

FALLBACK_MIN_TEMP = 30.0
FALLBACK_MAX_TEMP = 80.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up space-heating climate entities."""

    coordinator: AOSmithCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AOSmithSpaceHeatingClimate(coordinator, device_id)
        for device_id in coordinator.data
    )


class AOSmithSpaceHeatingClimate(AOSmithEntity, ClimateEntity):
    """Wall-hung boiler space-heating climate entity."""

    entity_description = SPACE_HEATING_DESCRIPTION
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _enable_turn_on_off_backwards_compatibility = False
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1

    def __init__(self, coordinator: AOSmithCoordinator, device_id: str) -> None:
        self._optimistic_hvac_mode: HVACMode | None = None
        self._optimistic_target_temperature: float | None = None
        super().__init__(coordinator, device_id)

    @property
    def min_temp(self) -> float:
        """Return minimum space-heating target temperature."""

        if not self.device:
            return FALLBACK_MIN_TEMP
        return as_float(lookup(self.device.raw, HEATING_MIN_TEMP_KEYS)) or FALLBACK_MIN_TEMP

    @property
    def max_temp(self) -> float:
        """Return maximum space-heating target temperature."""

        if not self.device:
            return FALLBACK_MAX_TEMP
        return as_float(lookup(self.device.raw, HEATING_MAX_TEMP_KEYS)) or FALLBACK_MAX_TEMP

    @property
    def current_temperature(self) -> float | None:
        """Return current heating outlet or room temperature."""

        if not self.device:
            return None
        return as_float(lookup(self.device.raw, HEATING_CURRENT_TEMP_KEYS))

    @property
    def target_temperature(self) -> float | None:
        """Return target space-heating temperature."""

        if not self.device:
            return self._optimistic_target_temperature
        value = as_float(lookup(self.device.raw, HEATING_TARGET_TEMP_KEYS))
        if value is not None:
            return value
        return self._optimistic_target_temperature

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Return current HVAC mode (OFF or HEAT)."""

        if not self.device:
            return self._optimistic_hvac_mode
        enabled = heating_enabled(self.device.raw)
        if enabled is None:
            return self._optimistic_hvac_mode
        return HVACMode.HEAT if enabled else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return current HVAC action based on heating mode and burner flame status."""

        mode = self.hvac_mode
        if mode == HVACMode.OFF:
            return HVACAction.OFF
        if mode == HVACMode.HEAT and self.device:
            burning = is_burning(self.device.raw)
            if burning is True:
                return HVACAction.HEATING
            if burning is False:
                return HVACAction.IDLE
        return None

    async def async_turn_on(self) -> None:
        """Turn space heating on."""

        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        """Turn space heating off."""

        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set space heating mode to HEAT or OFF."""

        if hvac_mode not in (HVACMode.OFF, HVACMode.HEAT):
            return
        raw = self.device.raw if self.device else {}
        enabled = hvac_mode == HVACMode.HEAT
        await self.coordinator.client.async_set_heating_enabled(
            self.device_id,
            enabled,
            product_type=product_type(raw),
            device_type=device_type(raw),
        )
        self._optimistic_hvac_mode = hvac_mode
        self.coordinator.async_update_device_fields(
            self.device_id,
            HEATING_STATE_KEYS,
            "1" if enabled else "0",
            fallback_key="centralHeating",
        )
        self.coordinator.async_schedule_refresh()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set space-heating target temperature."""

        if ATTR_TEMPERATURE not in kwargs:
            return
        temperature = int(round(float(kwargs[ATTR_TEMPERATURE])))
        raw = self.device.raw if self.device else {}
        await self.coordinator.client.async_set_heating_temperature(
            self.device_id,
            temperature,
            product_type=product_type(raw),
            device_type=device_type(raw),
        )
        self._optimistic_target_temperature = float(temperature)
        self.coordinator.async_update_device_fields(
            self.device_id,
            HEATING_TARGET_TEMP_KEYS,
            temperature,
            fallback_key="heatingTEMP",
        )
        self.coordinator.async_schedule_refresh()
