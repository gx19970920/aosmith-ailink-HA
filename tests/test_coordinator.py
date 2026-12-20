"""Unit tests for AOSmithCoordinator optimistic cache, debounced refresh, and backoff."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.aosmith_ailink.api import AOSmithApiError, AOSmithAuthError
from custom_components.aosmith_ailink.coordinator import AOSmithCoordinator
from custom_components.aosmith_ailink.models import (
    AOSmithDevice,
    DHW_TARGET_TEMP_KEYS,
    HEATING_STATE_KEYS,
)


class StubClient:
    """In-memory stub client for coordinator tests."""

    def __init__(self) -> None:
        self.devices: list[AOSmithDevice] = [
            AOSmithDevice(
                device_id="dev-1",
                name="Boiler",
                model="LL1GBQ24-E10",
                online=True,
                raw={"waterTEMP": "42", "SHC_On": "0"},
            )
        ]
        self.fail_auth = False
        self.realtime_error = False
        self.realtime_calls = 0
        self.device_calls = 0

    async def async_get_devices(self) -> list[AOSmithDevice]:
        self.device_calls += 1
        if self.fail_auth:
            raise AOSmithAuthError("token expired")
        return [
            AOSmithDevice(
                device_id=d.device_id,
                name=d.name,
                model=d.model,
                online=d.online,
                raw=dict(d.raw),
            )
            for d in self.devices
        ]

    async def async_get_realtime(self, device_id: str) -> dict[str, Any]:
        self.realtime_calls += 1
        if self.realtime_error:
            raise AOSmithApiError("realtime not supported")
        return {"code": 0, "data": {"waterFlow": "5.2"}}


async def test_targeted_optimistic_updates_and_normalized_unlock() -> None:
    hass = HomeAssistant()
    client = StubClient()
    coordinator = AOSmithCoordinator(hass, client, 60)
    await coordinator.async_config_entry_first_refresh()

    # Only the actually-existing key 'waterTEMP' should be written (not all candidate keys).
    updates = coordinator.async_update_device_fields(
        "dev-1", DHW_TARGET_TEMP_KEYS, 45.0, fallback_key="waterTEMP"
    )
    assert updates == {"waterTEMP": 45.0}
    assert "targetTemp" not in coordinator.data["dev-1"].raw
    assert coordinator.data["dev-1"].raw["waterTEMP"] == 45.0

    # Cloud still returns stale "42": optimistic override keeps 45.0.
    await coordinator.async_refresh()
    assert coordinator.data["dev-1"].raw["waterTEMP"] == 45.0

    # Cloud catches up with string "45" while optimistic holds float 45.0 -> unlocks immediately!
    client.devices[0].raw["waterTEMP"] = "45"
    await coordinator.async_refresh()
    assert coordinator.data["dev-1"].raw["waterTEMP"] == "45"
    assert "dev-1" not in coordinator._optimistic_updates

    # Targeted heating update writes only existing key 'SHC_On'.
    heat_updates = coordinator.async_update_device_fields(
        "dev-1", HEATING_STATE_KEYS, "1", fallback_key="centralHeating"
    )
    assert heat_updates == {"SHC_On": "1"}
    assert "heatingSwitch" not in coordinator.data["dev-1"].raw


async def test_optimistic_override_expires_after_ttl() -> None:
    hass = HomeAssistant()
    client = StubClient()
    coordinator = AOSmithCoordinator(hass, client, 60)
    await coordinator.async_config_entry_first_refresh()

    coordinator.async_update_device_cache("dev-1", {"waterTEMP": 50}, duration=0.01)
    assert coordinator.data["dev-1"].raw["waterTEMP"] == 50

    await asyncio.sleep(0.03)
    await coordinator.async_refresh()
    assert coordinator.data["dev-1"].raw["waterTEMP"] == "42"


async def test_debounced_delayed_refresh_and_cancel() -> None:
    hass = HomeAssistant()
    client = StubClient()
    coordinator = AOSmithCoordinator(hass, client, 60, refresh_delay=0.03)
    await coordinator.async_config_entry_first_refresh()
    assert coordinator.refresh_count == 0

    # Rapidly schedule twice -> debounced to a single refresh.
    coordinator.async_schedule_refresh()
    coordinator.async_schedule_refresh()
    assert coordinator.refresh_count == 0
    await asyncio.sleep(0.06)
    assert coordinator.refresh_count == 1

    # Schedule then cancel before timer fires -> no extra refresh.
    coordinator.async_schedule_refresh()
    coordinator.async_cancel_scheduled_refresh()
    await asyncio.sleep(0.06)
    assert coordinator.refresh_count == 1


async def test_auth_error_triggers_config_entry_auth_failed() -> None:
    hass = HomeAssistant()
    client = StubClient()
    client.fail_auth = True
    coordinator = AOSmithCoordinator(hass, client, 60)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator.async_config_entry_first_refresh()


async def test_realtime_endpoint_backoff_throttling() -> None:
    hass = HomeAssistant()
    client = StubClient()
    client.realtime_error = True
    coordinator = AOSmithCoordinator(hass, client, 60)

    await coordinator.async_config_entry_first_refresh()
    assert client.realtime_calls == 1

    # Immediate subsequent poll should skip realtime due to backoff.
    await coordinator.async_refresh()
    assert client.realtime_calls == 1
