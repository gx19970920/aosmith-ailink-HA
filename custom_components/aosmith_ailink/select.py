"""Select entity for A. O. Smith zero-cold-water / quick-wash cruise mode."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    QUICK_WASH_MODES,
    QUICK_WASH_MODE_TO_VALUE,
)
from .coordinator import AOSmithCoordinator
from .entity import AOSmithEntity
from .models import (
    QUICK_WASH_STATE_KEYS,
    device_type,
    product_type,
    quick_wash_mode,
)

QUICK_WASH_SELECT_DESCRIPTION = SelectEntityDescription(
    key="quick_wash_mode",
    translation_key="quick_wash_mode",
    icon="mdi:water-sync",
    options=list(QUICK_WASH_MODES),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up quick-wash select entities."""

    coordinator: AOSmithCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AOSmithQuickWashSelect(coordinator, device_id)
        for device_id in coordinator.data
    )


class AOSmithQuickWashSelect(AOSmithEntity, SelectEntity):
    """Select entity for zero-cold-water quick-wash cruise mode."""

    entity_description = QUICK_WASH_SELECT_DESCRIPTION

    @property
    def current_option(self) -> str | None:
        """Return currently active quick-wash mode."""

        if not self.device:
            return None
        return quick_wash_mode(self.device.raw)

    async def async_select_option(self, option: str) -> None:
        """Change quick-wash mode ('off', 'one_key', '24h')."""

        if option not in QUICK_WASH_MODE_TO_VALUE:
            raise HomeAssistantError(f"Unsupported quick-wash option: {option}")
        raw = self.device.raw if self.device else {}
        await self.coordinator.client.async_set_quick_wash_mode(
            self.device_id,
            option,
            product_type=product_type(raw),
            device_type=device_type(raw),
        )
        self.coordinator.async_update_device_fields(
            self.device_id,
            QUICK_WASH_STATE_KEYS,
            QUICK_WASH_MODE_TO_VALUE[option],
            fallback_key="preWork",
        )
        self.coordinator.async_schedule_refresh()
