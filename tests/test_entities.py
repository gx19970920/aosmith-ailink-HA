"""Unit tests for Scheme B entities, retired entity cleanup, and services."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.climate import (
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.water_heater import WaterHeaterEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.aosmith_ailink import (
    _cleanup_retired_entities,
    async_setup,
    async_unload_entry,
    update_listener,
)
from custom_components.aosmith_ailink.binary_sensor import (
    BINARY_SENSORS,
    AOSmithBinarySensor,
)
from custom_components.aosmith_ailink.climate import AOSmithSpaceHeatingClimate
from custom_components.aosmith_ailink.const import (
    CONF_ACCESS_TOKEN,
    CONF_BASE_URL,
    CONF_DEVICE_ID,
    CONF_VERIFY_SSL,
    DEFAULT_BASE_URL,
    DOMAIN,
    PLATFORMS,
    SERVICE_SET_HEATING,
    SERVICE_SET_QUICK_WASH_MODE,
    SERVICE_STOP_QUICK_WASH,
)
from custom_components.aosmith_ailink.coordinator import AOSmithCoordinator
from custom_components.aosmith_ailink.models import AOSmithDevice
from custom_components.aosmith_ailink.select import AOSmithQuickWashSelect
from custom_components.aosmith_ailink.sensor import SENSORS, AOSmithSensor
from custom_components.aosmith_ailink.water_heater import AOSmithWaterHeater


class RecordingClient:
    """Stub client recording control commands."""

    def __init__(self, device: AOSmithDevice) -> None:
        self.device = device
        self.commands: list[tuple[str, Any]] = []
        self.access_token = "tok-1"
        self.verify_ssl = True
        self.configured_device_id = device.device_id

    async def async_get_devices(self) -> list[AOSmithDevice]:
        return [
            AOSmithDevice(
                device_id=self.device.device_id,
                name=self.device.name,
                model=self.device.model,
                online=self.device.online,
                raw=dict(self.device.raw),
            )
        ]

    async def async_get_realtime(self, device_id: str) -> dict[str, Any]:
        return {"code": 0, "data": {}}

    async def async_set_water_temperature(self, device_id: str, temp: int | float, **kwargs: Any):
        self.commands.append(("water_temp", temp))
        return {"code": 0}

    async def async_set_heating_temperature(self, device_id: str, temp: int | float, **kwargs: Any):
        self.commands.append(("heating_temp", temp))
        return {"code": 0}

    async def async_set_heating_enabled(self, device_id: str, enabled: bool, **kwargs: Any):
        self.commands.append(("heating_enabled", enabled))
        return {"code": 0}

    async def async_set_quick_wash_mode(self, device_id: str, mode: str, **kwargs: Any):
        self.commands.append(("quick_wash", mode))
        return {"code": 0}

    async def async_invoke_method(self, device_id: str, method: str, params: dict[str, Any]):
        self.commands.append(("invoke", (method, params)))
        return {"code": 0}


def _sample_device(online: bool | None = True) -> AOSmithDevice:
    return AOSmithDevice(
        device_id="dev-1",
        name="Living Boiler",
        model="LL1GBQ24-E10",
        online=online,
        raw={
            "productMajorClassCode": "24",
            "profile_deviceType": "LL1GBQ24-E10",
            "fwVersion": "2.0.1",
            "waterOutTEMP": "43",
            "waterTEMP": "45",
            "waterTempSetMin": "35",
            "waterTempSetMax": "60",
            "heatingOutTEMP": "50",
            "heatingBackTEMP": "42",
            "heatingTEMP": "55",
            "warmTempSetMin": "30",
            "warmTempSetMax": "75",
            "centralHeating": "1",
            "fireState": "1",
            "preWork": "1",
            "pressureValue": "16",
            "COStatus": "0",
            "waterFlow": "6.5",
            "burningTime": "120",
            "faultCode": "0",
        },
    )


async def test_scheme_b_platforms_and_entities() -> None:
    assert PLATFORMS == [
        Platform.WATER_HEATER,
        Platform.CLIMATE,
        Platform.SELECT,
        Platform.SENSOR,
        Platform.BINARY_SENSOR,
    ]
    assert Platform.SWITCH not in PLATFORMS

    hass = HomeAssistant()
    device = _sample_device(online=True)
    client = RecordingClient(device)
    coordinator = AOSmithCoordinator(hass, client, 60, refresh_delay=60.0)
    await coordinator.async_config_entry_first_refresh()

    # Water heater
    wh = AOSmithWaterHeater(coordinator, "dev-1")
    assert wh.entity_description.translation_key == "domestic_hot_water"
    assert wh.supported_features == (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE | WaterHeaterEntityFeature.OPERATION_MODE
    )
    assert wh._attr_precision == 1.0
    assert wh._attr_target_temperature_step == 1.0
    assert wh.available is True
    assert wh.current_temperature == 43.0
    assert wh.target_temperature == 45.0
    assert wh.current_operation == "one_key"
    assert wh.device_info["sw_version"] == "2.0.1"

    await wh.async_set_temperature(**{ATTR_TEMPERATURE: 48})
    await wh.async_set_operation_mode("24h")
    assert client.commands[:2] == [("water_temp", 48), ("quick_wash", "24h")]
    assert wh.target_temperature == 48.0
    assert wh.current_operation == "24h"
    # No unmapped candidate keys injected!
    assert "targetTemp" not in coordinator.data["dev-1"].raw

    # Space heating climate
    clim = AOSmithSpaceHeatingClimate(coordinator, "dev-1")
    assert clim.entity_description.translation_key == "space_heating"
    assert clim.supported_features == (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    assert clim._enable_turn_on_off_backwards_compatibility is False
    assert clim.hvac_mode == HVACMode.HEAT
    assert clim.hvac_action == HVACAction.HEATING
    assert clim.max_temp == 75.0

    # Flame off while heating on -> IDLE
    coordinator.data["dev-1"].raw["fireState"] = "0"
    assert clim.hvac_action == HVACAction.IDLE

    # Turn off -> OFF
    await clim.async_turn_off()
    assert clim.hvac_mode == HVACMode.OFF
    assert clim.hvac_action == HVACAction.OFF

    # Select entity
    sel = AOSmithQuickWashSelect(coordinator, "dev-1")
    assert sel.entity_description.translation_key == "quick_wash_mode"
    assert sel.current_option == "24h"
    await sel.async_select_option("off")
    assert sel.current_option == "off"

    # Binary sensors
    bs_map = {
        desc.key: AOSmithBinarySensor(coordinator, "dev-1", desc)
        for desc in BINARY_SENSORS
    }
    assert bs_map["co_alarm"].entity_description.device_class == BinarySensorDeviceClass.CO
    assert bs_map["co_alarm"].is_on is False
    assert bs_map["burner_flame"].entity_description.device_class == BinarySensorDeviceClass.HEAT
    assert bs_map["burner_flame"].is_on is False
    assert bs_map["fault"].entity_description.device_class == BinarySensorDeviceClass.PROBLEM
    assert bs_map["fault"].entity_description.entity_category == EntityCategory.DIAGNOSTIC
    assert bs_map["fault"].is_on is False

    # Sensors (all 10, with safe numeric coercion)
    sensor_map = {desc.key: AOSmithSensor(coordinator, "dev-1", desc) for desc in SENSORS}
    assert len(sensor_map) == 10
    assert sensor_map["heating_water_pressure"].native_value == 1.6
    assert sensor_map["co_concentration"].native_value == "normal"
    assert sensor_map["heating_outlet_temperature"].native_value == 50.0
    assert sensor_map["heating_return_temperature"].native_value == 42.0
    assert sensor_map["heating_target_temperature"].native_value == 55.0
    assert sensor_map["domestic_hot_water_current_temperature"].native_value == 43.0
    assert sensor_map["domestic_hot_water_target_temperature"].native_value == 48.0
    assert sensor_map["domestic_hot_water_flow_rate"].native_value == 6.5
    assert sensor_map["cumulative_burning_time"].native_value == 120.0
    assert sensor_map["fault_code"].native_value == "0"
    assert sensor_map["fault_code"].entity_description.entity_category == EntityCategory.DIAGNOSTIC

    # Invalid placeholder string '--' in numeric sensor safely returns None!
    coordinator.data["dev-1"].raw["waterFlow"] = "--"
    assert sensor_map["domestic_hot_water_flow_rate"].native_value is None

    # Availability reflects device.online is not False
    coordinator.data["dev-1"] = _sample_device(online=False)
    assert wh.available is False
    assert clim.available is False
    coordinator.data["dev-1"] = _sample_device(online=None)
    assert wh.available is True

    coordinator.async_cancel_scheduled_refresh()


async def test_cleanup_retired_v02_entities() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(entry_id="entry-1")
    registry = er.async_get(hass)

    # Retired v0.2.x entities that MUST be removed
    registry.add(
        er.RegistryEntry("climate.aosmith_dev1_hot_water", Platform.CLIMATE, f"{DOMAIN}_dev1_hot_water", "entry-1")
    )
    registry.add(
        er.RegistryEntry("switch.aosmith_dev1_heating_mode", Platform.SWITCH, f"{DOMAIN}_dev1_heating_mode", "entry-1")
    )
    registry.add(
        er.RegistryEntry("switch.aosmith_dev1_one_key_quick_wash", Platform.SWITCH, f"{DOMAIN}_dev1_one_key_quick_wash", "entry-1")
    )
    registry.add(
        er.RegistryEntry("switch.aosmith_dev1_quick_wash_24h", Platform.SWITCH, f"{DOMAIN}_dev1_quick_wash_24h", "entry-1")
    )
    # Active v0.3.0 entities that MUST be preserved
    registry.add(
        er.RegistryEntry("climate.aosmith_dev1_space_heating", Platform.CLIMATE, f"{DOMAIN}_dev1_space_heating", "entry-1")
    )
    registry.add(
        er.RegistryEntry("sensor.aosmith_dev1_heating_water_pressure", Platform.SENSOR, f"{DOMAIN}_dev1_heating_water_pressure", "entry-1")
    )

    removed = _cleanup_retired_entities(hass, entry)
    assert removed == 4
    assert set(registry.entities) == {
        "climate.aosmith_dev1_space_heating",
        "sensor.aosmith_dev1_heating_water_pressure",
    }


async def test_services_and_update_listener() -> None:
    hass = HomeAssistant()
    await async_setup(hass, {})
    device = _sample_device()
    client = RecordingClient(device)
    coordinator = AOSmithCoordinator(hass, client, 60, refresh_delay=60.0)
    await coordinator.async_config_entry_first_refresh()

    entry = ConfigEntry(
        entry_id="entry-svc",
        data={
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "tok-1",
            CONF_DEVICE_ID: "dev-1",
            CONF_VERIFY_SSL: True,
        },
    )
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.services.async_call(DOMAIN, SERVICE_SET_HEATING, {"enabled": False})
    await hass.services.async_call(DOMAIN, SERVICE_SET_QUICK_WASH_MODE, {"mode": "24h"})
    await hass.services.async_call(DOMAIN, SERVICE_STOP_QUICK_WASH, {})
    assert client.commands == [
        ("heating_enabled", False),
        ("quick_wash", "24h"),
        ("quick_wash", "off"),
    ]

    # Background token sync with identical runtime state does NOT trigger reload.
    await update_listener(hass, entry)
    assert hass.config_entries.reloaded == []

    # Changing scan_interval in options DOES trigger reload.
    entry.options["scan_interval"] = 30
    await update_listener(hass, entry)
    assert hass.config_entries.reloaded == [entry.entry_id]

    assert await async_unload_entry(hass, entry) is True
    assert entry.entry_id not in hass.data[DOMAIN]


async def test_setup_entry_persists_login_token_and_cleans_retired_entities() -> None:
    import json
    from custom_components.aosmith_ailink import async_setup_entry
    from custom_components.aosmith_ailink.const import (
        CONF_FAMILY_ID,
        CONF_MOBILE,
        CONF_USER_ID,
        ENDPOINT_DEVICE_CURR_INFO,
        ENDPOINT_LOGIN,
        ENDPOINT_REALTIME,
    )
    from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

    class _FakeResp:
        def __init__(self, status: int, body: dict[str, Any]) -> None:
            self.status = status
            self._body = body

        async def text(self) -> str:
            return json.dumps(self._body)

        async def json(self, content_type: Any = None) -> dict[str, Any]:
            return self._body

    class _FakeSession:
        async def request(self, method: str, url: str, **kwargs: Any) -> _FakeResp:
            if url.endswith(ENDPOINT_LOGIN):
                return _FakeResp(
                    200,
                    {"code": 0, "data": {"accessToken": "persisted-login-token"}},
                )
            if url.endswith(ENDPOINT_DEVICE_CURR_INFO):
                return _FakeResp(
                    200,
                    {
                        "code": 0,
                        "data": [
                            {
                                "deviceId": "dev-1",
                                "deviceName": "Boiler",
                                "online": True,
                            }
                        ],
                    },
                )
            if url.endswith(ENDPOINT_REALTIME):
                return _FakeResp(200, {"code": 0, "data": {}})
            return _FakeResp(200, {"code": 0, "data": []})

    hass = HomeAssistant()
    hass._test_session = _FakeSession()  # type: ignore[attr-defined]
    entry = ConfigEntry(
        entry_id="entry-e2e",
        data={
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_USERNAME: "13800138000",
            CONF_PASSWORD: "pw",
            CONF_MOBILE: "13800138000",
            CONF_USER_ID: "u-1",
            CONF_FAMILY_ID: "f-1",
            CONF_DEVICE_ID: "dev-1",
        },
        options={CONF_ACCESS_TOKEN: ""},
    )
    hass.config_entries.add_entry(entry)

    registry = er.async_get(hass)
    registry.add(
        er.RegistryEntry(
            "switch.aosmith_dev1_heating_mode",
            Platform.SWITCH,
            f"{DOMAIN}_dev-1_heating_mode",
            entry.entry_id,
        )
    )

    assert await async_setup_entry(hass, entry) is True
    assert entry.data[CONF_ACCESS_TOKEN] == "persisted-login-token"
    assert CONF_ACCESS_TOKEN not in entry.options
    assert "switch.aosmith_dev1_heating_mode" not in registry.entities
    assert hass.config_entries.forwarded == [(entry.entry_id, PLATFORMS)]
