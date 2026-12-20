"""Entity helpers for A. O. Smith AILink."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AOSmithCoordinator
from .models import AOSmithDevice, firmware_version, serial_number


class AOSmithEntity(CoordinatorEntity[AOSmithCoordinator]):
    """Base entity for A. O. Smith AILink devices."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AOSmithCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self.device_id = device_id
        self._attr_unique_id = f"{DOMAIN}_{device_id}_{self.entity_description.key}"
        self._attr_suggested_object_id = (
            f"aosmith_{device_id.lower()}_{self.entity_description.key}"
        )

    @property
    def device(self) -> AOSmithDevice | None:
        """Return the current device payload."""

        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self.device_id)

    @property
    def available(self) -> bool:
        """Return True when coordinator is healthy and device is not explicitly offline."""

        if not super().available:
            return False
        device = self.device
        if device is None:
            return False
        return device.online is not False

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant device info."""

        device = self.device
        info: dict[str, object] = {
            "identifiers": {(DOMAIN, self.device_id)},
            "manufacturer": "A. O. Smith",
            "name": device.name if device else self.device_id,
            "model": device.model if device else None,
        }
        if device:
            sw_ver = firmware_version(device.raw)
            if sw_ver:
                info["sw_version"] = sw_ver
            sn = serial_number(device.raw)
            if sn:
                info["serial_number"] = sn
        return DeviceInfo(**info)
