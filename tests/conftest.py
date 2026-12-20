"""Pytest configuration and lightweight Home Assistant / voluptuous shims."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import IntFlag, StrEnum
import inspect
from pathlib import Path
import sys
import types
from typing import Any, Generic, TypeVar

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def pytest_configure(config: pytest.Config) -> None:
    """Install lightweight Home Assistant / voluptuous stubs if not present."""

    _install_voluptuous_stub()
    _install_homeassistant_stubs()


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Execute async test functions via asyncio.run when pytest-asyncio is unavailable."""

    test_fn = pyfuncitem.obj
    if inspect.iscoroutinefunction(test_fn):
        funcargs = pyfuncitem.funcargs
        sig = inspect.signature(test_fn)
        kwargs = {name: funcargs[name] for name in sig.parameters if name in funcargs}
        asyncio.run(test_fn(**kwargs))
        return True
    return None


def _install_voluptuous_stub() -> None:
    if "voluptuous" in sys.modules:
        return
    try:
        import voluptuous  # noqa: F401

        return
    except ModuleNotFoundError:
        pass

    vol = types.ModuleType("voluptuous")

    class Invalid(Exception):
        pass

    class Marker:
        def __init__(self, schema: Any, default: Any = ..., description: Any = None) -> None:
            self.schema = schema
            self.default = default
            self.description = description

        def __hash__(self) -> int:
            return hash((type(self), self.schema))

        def __eq__(self, other: object) -> bool:
            return isinstance(other, type(self)) and self.schema == other.schema

        def __repr__(self) -> str:
            return f"{type(self).__name__}({self.schema!r})"

    class Required(Marker):
        pass

    class Optional(Marker):
        pass

    class In:
        def __init__(self, container: Any) -> None:
            self.container = container

        def __call__(self, value: Any) -> Any:
            if value not in self.container:
                raise Invalid(f"{value!r} not in {self.container!r}")
            return value

    class Coerce:
        def __init__(self, typ: type) -> None:
            self.type = typ

        def __call__(self, value: Any) -> Any:
            try:
                return self.type(value)
            except (TypeError, ValueError) as err:
                raise Invalid(str(err)) from err

    class Range:
        def __init__(self, min: float | None = None, max: float | None = None) -> None:
            self.min = min
            self.max = max

        def __call__(self, value: Any) -> Any:
            if self.min is not None and value < self.min:
                raise Invalid(f"{value} < {self.min}")
            if self.max is not None and value > self.max:
                raise Invalid(f"{value} > {self.max}")
            return value

    class All:
        def __init__(self, *validators: Any) -> None:
            self.validators = validators

        def __call__(self, value: Any) -> Any:
            current = value
            for validator in self.validators:
                current = validator(current)
            return current

    class Schema:
        def __init__(self, schema: dict[Any, Any]) -> None:
            self.schema = schema

        def __call__(self, data: Mapping[str, Any]) -> dict[str, Any]:
            result = dict(data)
            for marker, validator in self.schema.items():
                key = marker.schema if isinstance(marker, Marker) else marker
                if key not in result:
                    if isinstance(marker, Marker) and marker.default is not ...:
                        result[key] = marker.default
                    elif isinstance(marker, Required):
                        raise Invalid(f"required key not provided: {key}")
                    continue
                val = result[key]
                if callable(validator) and validator not in (str, int, float, bool, dict):
                    result[key] = validator(val)
                elif validator is int and not isinstance(val, int):
                    result[key] = int(val)
                elif validator is bool and not isinstance(val, bool):
                    result[key] = bool(val)
            return result

    vol.Invalid = Invalid
    vol.Marker = Marker
    vol.Required = Required
    vol.Optional = Optional
    vol.In = In
    vol.Coerce = Coerce
    vol.Range = Range
    vol.All = All
    vol.Schema = Schema
    sys.modules["voluptuous"] = vol


def _install_homeassistant_stubs() -> None:
    if "homeassistant" in sys.modules:
        return
    try:
        import homeassistant  # noqa: F401

        return
    except ModuleNotFoundError:
        pass

    def _make_module(name: str) -> types.ModuleType:
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        if "." in name:
            parent_name, attr = name.rsplit(".", 1)
            parent = sys.modules.get(parent_name) or _make_module(parent_name)
            setattr(parent, attr, mod)
        return mod

    ha = _make_module("homeassistant")
    ha.__path__ = []

    # homeassistant.const
    const = _make_module("homeassistant.const")

    class Platform(StrEnum):
        BINARY_SENSOR = "binary_sensor"
        CLIMATE = "climate"
        SELECT = "select"
        SENSOR = "sensor"
        SWITCH = "switch"
        WATER_HEATER = "water_heater"

    class EntityCategory(StrEnum):
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    class UnitOfTemperature(StrEnum):
        CELSIUS = "°C"

    class UnitOfPressure(StrEnum):
        BAR = "bar"

    class UnitOfTime(StrEnum):
        DAYS = "d"

    const.Platform = Platform
    const.EntityCategory = EntityCategory
    const.UnitOfTemperature = UnitOfTemperature
    const.UnitOfPressure = UnitOfPressure
    const.UnitOfTime = UnitOfTime
    const.CONF_PASSWORD = "password"
    const.CONF_SCAN_INTERVAL = "scan_interval"
    const.CONF_USERNAME = "username"
    const.ATTR_TEMPERATURE = "temperature"
    const.PRECISION_WHOLE = 1.0

    # homeassistant.exceptions
    exceptions = _make_module("homeassistant.exceptions")

    class HomeAssistantError(Exception):
        pass

    class ConfigEntryAuthFailed(HomeAssistantError):
        pass

    exceptions.HomeAssistantError = HomeAssistantError
    exceptions.ConfigEntryAuthFailed = ConfigEntryAuthFailed

    # homeassistant.core
    core = _make_module("homeassistant.core")

    def callback(func: Callable[..., Any]) -> Callable[..., Any]:
        return func

    class ServiceCall:
        def __init__(self, domain: str, service: str, data: dict[str, Any] | None = None) -> None:
            self.domain = domain
            self.service = service
            self.data = dict(data or {})

    class ServiceRegistry:
        def __init__(self) -> None:
            self._handlers: dict[tuple[str, str], tuple[Callable[..., Any], Any]] = {}

        def async_register(
            self,
            domain: str,
            service: str,
            handler: Callable[..., Any],
            schema: Any = None,
        ) -> None:
            self._handlers[(domain, service)] = (handler, schema)

        def has_service(self, domain: str, service: str) -> bool:
            return (domain, service) in self._handlers

        async def async_call(
            self,
            domain: str,
            service: str,
            service_data: dict[str, Any] | None = None,
        ) -> None:
            handler, schema = self._handlers[(domain, service)]
            payload = dict(service_data or {})
            if schema is not None:
                payload = schema(payload)
            await handler(ServiceCall(domain, service, payload))

    class ConfigEntriesManager:
        def __init__(self) -> None:
            self._entries: dict[str, Any] = {}
            self.forwarded: list[tuple[str, list[Any]]] = []
            self.unloaded: list[tuple[str, list[Any]]] = []
            self.reloaded: list[str] = []

        def add_entry(self, entry: Any) -> None:
            self._entries[entry.entry_id] = entry

        def async_get_entry(self, entry_id: str) -> Any:
            return self._entries.get(entry_id)

        def async_update_entry(
            self,
            entry: Any,
            *,
            data: Mapping[str, Any] | None = None,
            options: Mapping[str, Any] | None = None,
            unique_id: str | None = None,
        ) -> bool:
            changed = False
            if data is not None:
                entry.data = dict(data)
                changed = True
            if options is not None:
                entry.options = dict(options)
                changed = True
            if unique_id is not None:
                entry.unique_id = unique_id
                changed = True
            return changed

        async def async_forward_entry_setups(self, entry: Any, platforms: list[Any]) -> None:
            self.forwarded.append((entry.entry_id, list(platforms)))

        async def async_unload_platforms(self, entry: Any, platforms: list[Any]) -> bool:
            self.unloaded.append((entry.entry_id, list(platforms)))
            return True

        async def async_reload(self, entry_id: str) -> bool:
            self.reloaded.append(entry_id)
            return True

    class HomeAssistant:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self.services = ServiceRegistry()
            self.config_entries = ConfigEntriesManager()
            self._tasks: list[asyncio.Task[Any]] = []

        def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
            task = asyncio.ensure_future(coro)
            self._tasks.append(task)
            return task

    core.CALLBACK_TYPE = Callable[[], None]
    core.callback = callback
    core.HomeAssistant = HomeAssistant
    core.ServiceCall = ServiceCall

    # homeassistant.config_entries
    ce = _make_module("homeassistant.config_entries")

    class AbortFlow(Exception):
        def __init__(self, reason: str) -> None:
            super().__init__(reason)
            self.reason = reason

    class ConfigEntry:
        def __init__(
            self,
            *,
            entry_id: str = "test_entry",
            domain: str = "aosmith_ailink",
            title: str = "A. O. Smith AILink",
            data: Mapping[str, Any] | None = None,
            options: Mapping[str, Any] | None = None,
            unique_id: str | None = None,
        ) -> None:
            self.entry_id = entry_id
            self.domain = domain
            self.title = title
            self.data = dict(data or {})
            self.options = dict(options or {})
            self.unique_id = unique_id
            self.update_listeners: list[Callable[..., Any]] = []
            self.unload_callbacks: list[Callable[[], None]] = []

        def add_update_listener(self, listener: Callable[..., Any]) -> Callable[[], None]:
            self.update_listeners.append(listener)

            def _remove() -> None:
                if listener in self.update_listeners:
                    self.update_listeners.remove(listener)

            return _remove

        def async_on_unload(self, func: Callable[[], None]) -> None:
            self.unload_callbacks.append(func)

    class ConfigFlow:
        def __init_subclass__(cls, *, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls.DOMAIN = domain

        hass: HomeAssistant
        context: dict[str, Any]
        _unique_id: str | None = None
        _existing_unique_ids: set[str]

        async def async_set_unique_id(self, unique_id: str | None = None) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            existing = getattr(self, "_existing_unique_ids", set())
            if self._unique_id and self._unique_id in existing:
                raise AbortFlow("already_configured")

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
                "description_placeholders": description_placeholders or {},
            }

        def async_create_entry(
            self,
            *,
            title: str,
            data: Mapping[str, Any],
            options: Mapping[str, Any] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "create_entry",
                "title": title,
                "data": dict(data),
                "options": dict(options or {}),
            }

        def async_abort(self, *, reason: str) -> dict[str, Any]:
            return {"type": "abort", "reason": reason}

    class OptionsFlow:
        """Mirrors HA 2024.12+ where config_entry is a read-only property."""

        _config_entry: ConfigEntry

        @property
        def config_entry(self) -> ConfigEntry:
            return self._config_entry

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(self, *, title: str, data: Mapping[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": dict(data)}

    ce.AbortFlow = AbortFlow
    ce.ConfigEntry = ConfigEntry
    ce.ConfigFlow = ConfigFlow
    ce.OptionsFlow = OptionsFlow

    # homeassistant.helpers
    _make_module("homeassistant.helpers")

    # homeassistant.helpers.aiohttp_client
    aiohttp_helper = _make_module("homeassistant.helpers.aiohttp_client")
    aiohttp_helper.async_get_clientsession = lambda hass, verify_ssl=True: getattr(
        hass, "_test_session", None
    )

    # homeassistant.helpers.device_registry
    dr = _make_module("homeassistant.helpers.device_registry")

    class DeviceInfo(dict):
        pass

    dr.DeviceInfo = DeviceInfo

    # homeassistant.helpers.entity
    entity_mod = _make_module("homeassistant.helpers.entity")

    @dataclass(frozen=True, kw_only=True)
    class EntityDescription:
        key: str
        device_class: Any = None
        entity_category: Any = None
        entity_registry_enabled_default: bool = True
        icon: str | None = None
        name: str | None = None
        translation_key: str | None = None

    entity_mod.EntityDescription = EntityDescription

    # homeassistant.helpers.entity_platform
    ep = _make_module("homeassistant.helpers.entity_platform")
    ep.AddEntitiesCallback = Callable[[Any], None]

    # homeassistant.helpers.entity_registry
    er = _make_module("homeassistant.helpers.entity_registry")

    @dataclass
    class RegistryEntry:
        entity_id: str
        domain: str
        unique_id: str
        config_entry_id: str

    class EntityRegistry:
        def __init__(self) -> None:
            self.entities: dict[str, RegistryEntry] = {}

        def add(self, entry: RegistryEntry) -> None:
            self.entities[entry.entity_id] = entry

        def async_remove(self, entity_id: str) -> None:
            self.entities.pop(entity_id, None)

    def async_get(hass: HomeAssistant) -> EntityRegistry:
        return hass.data.setdefault("_entity_registry", EntityRegistry())

    def async_entries_for_config_entry(
        registry: EntityRegistry,
        config_entry_id: str,
    ) -> list[RegistryEntry]:
        return [
            item
            for item in list(registry.entities.values())
            if item.config_entry_id == config_entry_id
        ]

    er.RegistryEntry = RegistryEntry
    er.EntityRegistry = EntityRegistry
    er.async_get = async_get
    er.async_entries_for_config_entry = async_entries_for_config_entry

    # homeassistant.helpers.event
    event_mod = _make_module("homeassistant.helpers.event")

    def async_call_later(
        hass: HomeAssistant,
        delay: float,
        action: Callable[[datetime], None],
    ) -> Callable[[], None]:
        loop = asyncio.get_running_loop()
        handle = loop.call_later(delay, lambda: action(datetime.now()))

        def _cancel() -> None:
            handle.cancel()

        return _cancel

    event_mod.async_call_later = async_call_later

    # homeassistant.helpers.update_coordinator
    uc = _make_module("homeassistant.helpers.update_coordinator")
    T = TypeVar("T")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator(Generic[T]):
        def __init__(
            self,
            hass: HomeAssistant,
            logger: Any,
            *,
            name: str,
            update_interval: timedelta | None = None,
            config_entry: ConfigEntry | None = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.config_entry = config_entry
            self.data: Any = None
            self.last_update_success = True
            self._listeners: list[Callable[[], None]] = []
            self.refresh_count = 0

        def async_update_listeners(self) -> None:
            for listener in list(self._listeners):
                listener()

        async def _async_update_data(self) -> Any:
            raise NotImplementedError

        async def async_refresh(self) -> None:
            self.refresh_count += 1
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
            except ConfigEntryAuthFailed:
                self.last_update_success = False
                raise
            except UpdateFailed:
                self.last_update_success = False

        async def async_request_refresh(self) -> None:
            await self.async_refresh()

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()
            self.last_update_success = True

    class CoordinatorEntity(Generic[T]):
        def __init__(self, coordinator: Any) -> None:
            self.coordinator = coordinator

        @property
        def available(self) -> bool:
            return bool(self.coordinator.last_update_success)

    uc.UpdateFailed = UpdateFailed
    uc.DataUpdateCoordinator = DataUpdateCoordinator
    uc.CoordinatorEntity = CoordinatorEntity

    # homeassistant.components
    _make_module("homeassistant.components")

    # homeassistant.components.diagnostics
    diag = _make_module("homeassistant.components.diagnostics")
    REDACTED = "**REDACTED**"

    def async_redact_data(data: Any, to_redact: set[str] | frozenset[str]) -> Any:
        if isinstance(data, Mapping):
            return {
                k: REDACTED if k in to_redact else async_redact_data(v, to_redact)
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [async_redact_data(item, to_redact) for item in data]
        return data

    diag.REDACTED = REDACTED
    diag.async_redact_data = async_redact_data

    # homeassistant.components.water_heater
    wh = _make_module("homeassistant.components.water_heater")

    class WaterHeaterEntityFeature(IntFlag):
        TARGET_TEMPERATURE = 1
        OPERATION_MODE = 2
        AWAY_MODE = 4
        ON_OFF = 8

    class WaterHeaterEntity:
        _attr_supported_features: Any = 0
        _attr_operation_list: list[str] | None = None

        @property
        def supported_features(self) -> Any:
            return self._attr_supported_features

        @property
        def operation_list(self) -> list[str] | None:
            return self._attr_operation_list

    wh.WaterHeaterEntityFeature = WaterHeaterEntityFeature
    wh.WaterHeaterEntity = WaterHeaterEntity

    # homeassistant.components.climate
    climate = _make_module("homeassistant.components.climate")
    climate_const = _make_module("homeassistant.components.climate.const")

    class ClimateEntityFeature(IntFlag):
        TARGET_TEMPERATURE = 1
        TURN_OFF = 128
        TURN_ON = 256

    class HVACMode(StrEnum):
        OFF = "off"
        HEAT = "heat"

    class HVACAction(StrEnum):
        OFF = "off"
        HEATING = "heating"
        IDLE = "idle"

    @dataclass(frozen=True, kw_only=True)
    class ClimateEntityDescription(EntityDescription):
        pass

    class ClimateEntity:
        _attr_supported_features: Any = 0
        _attr_hvac_modes: list[HVACMode] = []

        @property
        def supported_features(self) -> Any:
            return self._attr_supported_features

        @property
        def hvac_modes(self) -> list[HVACMode]:
            return self._attr_hvac_modes

    climate.ClimateEntity = ClimateEntity
    climate.ClimateEntityDescription = ClimateEntityDescription
    climate.ClimateEntityFeature = ClimateEntityFeature
    climate.HVACMode = HVACMode
    climate.HVACAction = HVACAction
    climate_const.ClimateEntityFeature = ClimateEntityFeature
    climate_const.HVACMode = HVACMode
    climate_const.HVACAction = HVACAction

    # homeassistant.components.select
    select = _make_module("homeassistant.components.select")

    @dataclass(frozen=True, kw_only=True)
    class SelectEntityDescription(EntityDescription):
        options: list[str] | None = None

    class SelectEntity:
        entity_description: SelectEntityDescription

        @property
        def options(self) -> list[str]:
            return list(self.entity_description.options or [])

    select.SelectEntity = SelectEntity
    select.SelectEntityDescription = SelectEntityDescription

    # homeassistant.components.binary_sensor
    bs = _make_module("homeassistant.components.binary_sensor")

    class BinarySensorDeviceClass(StrEnum):
        CO = "carbon_monoxide"
        HEAT = "heat"
        PROBLEM = "problem"

    @dataclass(frozen=True, kw_only=True)
    class BinarySensorEntityDescription(EntityDescription):
        pass

    class BinarySensorEntity:
        pass

    bs.BinarySensorDeviceClass = BinarySensorDeviceClass
    bs.BinarySensorEntity = BinarySensorEntity
    bs.BinarySensorEntityDescription = BinarySensorEntityDescription

    # homeassistant.components.sensor
    sensor = _make_module("homeassistant.components.sensor")

    class SensorDeviceClass(StrEnum):
        PRESSURE = "pressure"
        TEMPERATURE = "temperature"
        DURATION = "duration"

    class SensorStateClass(StrEnum):
        MEASUREMENT = "measurement"
        TOTAL_INCREASING = "total_increasing"

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription(EntityDescription):
        native_unit_of_measurement: str | None = None
        state_class: SensorStateClass | None = None

    class SensorEntity:
        pass

    sensor.SensorDeviceClass = SensorDeviceClass
    sensor.SensorStateClass = SensorStateClass
    sensor.SensorEntity = SensorEntity
    sensor.SensorEntityDescription = SensorEntityDescription
