"""Binary sensors for A. O. Smith wall-hung boilers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import AOSmithCoordinator
from .entity import AOSmithEntity
from .models import co_alarm, has_fault, is_burning


@dataclass(frozen=True, kw_only=True)
class AOSmithBinarySensorDescription(BinarySensorEntityDescription):
    """Binary sensor description for A. O. Smith devices."""

    value_fn: Callable[[Mapping[str, Any]], bool | None]


BINARY_SENSORS: tuple[AOSmithBinarySensorDescription, ...] = (
    AOSmithBinarySensorDescription(
        key="co_alarm",
        translation_key="co_alarm",
        device_class=BinarySensorDeviceClass.CO,
        value_fn=co_alarm,
    ),
    AOSmithBinarySensorDescription(
        key="burner_flame",
        translation_key="burner_flame",
        device_class=BinarySensorDeviceClass.HEAT,
        icon="mdi:fire",
        value_fn=is_burning,
    ),
    AOSmithBinarySensorDescription(
        key="fault",
        translation_key="fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=has_fault,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensors."""

    coordinator: AOSmithCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AOSmithBinarySensor(coordinator, device_id, description)
        for device_id in coordinator.data
        for description in BINARY_SENSORS
    )


class AOSmithBinarySensor(AOSmithEntity, BinarySensorEntity):
    """Binary sensor backed by the normalized boiler payload."""

    entity_description: AOSmithBinarySensorDescription

    def __init__(
        self,
        coordinator: AOSmithCoordinator,
        device_id: str,
        description: AOSmithBinarySensorDescription,
    ) -> None:
        self.entity_description = description
        super().__init__(coordinator, device_id)

    @property
    def is_on(self) -> bool | None:
        """Return whether the binary condition is active."""

        if not self.device:
            return None
        return self.entity_description.value_fn(self.device.raw)
