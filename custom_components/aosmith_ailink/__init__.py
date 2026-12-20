"""A. O. Smith China AILink custom integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import AOSmithAuthError, AOSmithClient
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_BASE_URL,
    CONF_DEVICE_ID,
    CONF_FAMILY_ID,
    CONF_MOBILE,
    CONF_USER_ID,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
    PLATFORMS,
    QUICK_WASH_24H,
    QUICK_WASH_MODES,
    QUICK_WASH_MODE_TO_VALUE,
    QUICK_WASH_OFF,
    QUICK_WASH_ONE_KEY,
    RETIRED_CLIMATE_UNIQUE_ID_SUFFIXES,
    RETIRED_SWITCH_UNIQUE_ID_SUFFIXES,
    SERVICE_INVOKE_METHOD,
    SERVICE_SET_HEATING,
    SERVICE_SET_QUICK_WASH_MODE,
    SERVICE_START_24H_QUICK_WASH,
    SERVICE_START_ONE_KEY_QUICK_WASH,
    SERVICE_STOP_QUICK_WASH,
)
from .coordinator import AOSmithCoordinator
from .models import (
    HEATING_STATE_KEYS,
    QUICK_WASH_STATE_KEYS,
    clean_str,
    device_type as get_device_type,
    product_type as get_product_type,
)

_LOGGER = logging.getLogger(__name__)


def resolve_access_token(entry: ConfigEntry) -> str | None:
    """Return the effective access token without letting a blank option wipe data."""

    return clean_str(entry.options.get(CONF_ACCESS_TOKEN)) or clean_str(
        entry.data.get(CONF_ACCESS_TOKEN)
    )


def _resolve_scan_interval(entry: ConfigEntry) -> int:
    return int(
        entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    )


def _resolve_verify_ssl(entry: ConfigEntry) -> bool:
    return bool(entry.options.get(CONF_VERIFY_SSL, entry.data.get(CONF_VERIFY_SSL, True)))


def _cleanup_retired_entities(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Remove retired v0.2.x climate/switch entity registry entries for this config entry."""

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    removed = 0
    for entity_entry in entries:
        is_retired_climate = (
            entity_entry.domain == Platform.CLIMATE
            and entity_entry.unique_id.endswith(RETIRED_CLIMATE_UNIQUE_ID_SUFFIXES)
        )
        is_retired_switch = (
            entity_entry.domain == Platform.SWITCH
            and entity_entry.unique_id.endswith(RETIRED_SWITCH_UNIQUE_ID_SUFFIXES)
        )
        if is_retired_climate or is_retired_switch:
            registry.async_remove(entity_entry.entity_id)
            removed += 1
            _LOGGER.info(
                "Removed retired v0.2.x entity %s (%s)",
                entity_entry.entity_id,
                entity_entry.unique_id,
            )
    return removed


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up integration services."""

    hass.data.setdefault(DOMAIN, {})

    async def async_invoke_method(call: ServiceCall) -> None:
        coordinator = _coordinator_from_call(hass, call)
        device_id = _device_id_from_call(call, coordinator)
        method = call.data["method"]
        params = call.data.get("params") or {}
        await coordinator.client.async_invoke_method(device_id, method, params)
        _LOGGER.info("A. O. Smith invoke_method %s completed for %s", method, device_id)
        coordinator.async_schedule_refresh()

    async def async_set_heating(call: ServiceCall) -> None:
        coordinator = _coordinator_from_call(hass, call)
        device_id = _device_id_from_call(call, coordinator)
        prod_type, dev_type = _device_profile(coordinator, device_id)
        enabled = bool(call.data["enabled"])
        await coordinator.client.async_set_heating_enabled(
            device_id,
            enabled,
            product_type=prod_type,
            device_type=dev_type,
        )
        coordinator.async_update_device_fields(
            device_id,
            HEATING_STATE_KEYS,
            "1" if enabled else "0",
            fallback_key="centralHeating",
        )
        coordinator.async_schedule_refresh()

    async def _async_apply_quick_wash_mode(call: ServiceCall, mode: str) -> None:
        coordinator = _coordinator_from_call(hass, call)
        device_id = _device_id_from_call(call, coordinator)
        prod_type, dev_type = _device_profile(coordinator, device_id)
        await coordinator.client.async_set_quick_wash_mode(
            device_id,
            mode,
            product_type=prod_type,
            device_type=dev_type,
        )
        coordinator.async_update_device_fields(
            device_id,
            QUICK_WASH_STATE_KEYS,
            QUICK_WASH_MODE_TO_VALUE[mode],
            fallback_key="preWork",
        )
        coordinator.async_schedule_refresh()

    async def async_start_one_key_quick_wash(call: ServiceCall) -> None:
        await _async_apply_quick_wash_mode(call, QUICK_WASH_ONE_KEY)

    async def async_start_24h_quick_wash(call: ServiceCall) -> None:
        await _async_apply_quick_wash_mode(call, QUICK_WASH_24H)

    async def async_stop_quick_wash(call: ServiceCall) -> None:
        await _async_apply_quick_wash_mode(call, QUICK_WASH_OFF)

    async def async_set_quick_wash_mode(call: ServiceCall) -> None:
        await _async_apply_quick_wash_mode(call, str(call.data["mode"]))

    hass.services.async_register(
        DOMAIN,
        SERVICE_INVOKE_METHOD,
        async_invoke_method,
        schema=vol.Schema(
            {
                vol.Optional(CONF_DEVICE_ID): str,
                vol.Optional("entry_id"): str,
                vol.Required("method"): str,
                vol.Optional("params", default={}): dict,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_HEATING,
        async_set_heating,
        schema=vol.Schema(
            {
                vol.Optional(CONF_DEVICE_ID): str,
                vol.Optional("entry_id"): str,
                vol.Required("enabled"): bool,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_START_ONE_KEY_QUICK_WASH,
        async_start_one_key_quick_wash,
        schema=vol.Schema({vol.Optional(CONF_DEVICE_ID): str, vol.Optional("entry_id"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_START_24H_QUICK_WASH,
        async_start_24h_quick_wash,
        schema=vol.Schema({vol.Optional(CONF_DEVICE_ID): str, vol.Optional("entry_id"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_STOP_QUICK_WASH,
        async_stop_quick_wash,
        schema=vol.Schema({vol.Optional(CONF_DEVICE_ID): str, vol.Optional("entry_id"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_QUICK_WASH_MODE,
        async_set_quick_wash_mode,
        schema=vol.Schema(
            {
                vol.Optional(CONF_DEVICE_ID): str,
                vol.Optional("entry_id"): str,
                vol.Required("mode"): vol.In(QUICK_WASH_MODES),
            }
        ),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up A. O. Smith AILink from a config entry."""

    data = entry.data
    access_token = resolve_access_token(entry)
    verify_ssl = _resolve_verify_ssl(entry)
    scan_interval = _resolve_scan_interval(entry)
    session = async_get_clientsession(hass, verify_ssl=verify_ssl)

    def _handle_token_update(new_token: str) -> None:
        updated_data = dict(entry.data)
        updated_data[CONF_ACCESS_TOKEN] = new_token
        updated_options = dict(entry.options)
        updated_options.pop(CONF_ACCESS_TOKEN, None)
        hass.config_entries.async_update_entry(
            entry,
            data=updated_data,
            options=updated_options,
        )

    client = AOSmithClient(
        session,
        data[CONF_BASE_URL],
        username=data.get(CONF_USERNAME),
        password=data.get(CONF_PASSWORD),
        access_token=access_token,
        family_id=data.get(CONF_FAMILY_ID),
        mobile=data.get(CONF_MOBILE),
        user_id=data.get(CONF_USER_ID),
        device_id=data.get(CONF_DEVICE_ID),
        timeout=DEFAULT_TIMEOUT,
        verify_ssl=verify_ssl,
        on_token_update=_handle_token_update,
    )
    if not client.access_token and data.get(CONF_USERNAME) and data.get(CONF_PASSWORD):
        try:
            await client.async_login()
        except AOSmithAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err

    coordinator = AOSmithCoordinator(
        hass,
        client,
        scan_interval,
        config_entry=entry,
    )
    await coordinator.async_config_entry_first_refresh()

    _cleanup_retired_entities(hass, entry)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.async_cancel_scheduled_refresh)
    entry.async_on_unload(entry.add_update_listener(update_listener))

    return True


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when user-facing options or config change."""

    coordinator: AOSmithCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        current_interval = (
            int(coordinator.update_interval.total_seconds())
            if coordinator.update_interval
            else DEFAULT_SCAN_INTERVAL
        )
        same_interval = current_interval == _resolve_scan_interval(entry)
        same_verify_ssl = coordinator.client.verify_ssl == _resolve_verify_ssl(entry)
        same_token = coordinator.client.access_token == resolve_access_token(entry)
        if same_interval and same_verify_ssl and same_token:
            return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""

    coordinator: AOSmithCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        coordinator.async_cancel_scheduled_refresh()

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


def _coordinator_from_call(hass: HomeAssistant, call: ServiceCall) -> AOSmithCoordinator:
    """Return the coordinator targeted by a service call."""

    coordinators: dict[str, AOSmithCoordinator] = hass.data.get(DOMAIN, {})
    if not coordinators:
        raise HomeAssistantError("No A. O. Smith AILink config entry is loaded")

    entry_id = call.data.get("entry_id")
    if entry_id:
        coordinator = coordinators.get(entry_id)
        if not coordinator:
            raise HomeAssistantError(f"A. O. Smith AILink entry_id not found: {entry_id}")
        return coordinator

    device_id = call.data.get(CONF_DEVICE_ID)
    if device_id:
        for coordinator in coordinators.values():
            if device_id in (coordinator.data or {}) or coordinator.client.configured_device_id == device_id:
                return coordinator
        raise HomeAssistantError(f"A. O. Smith device_id not found: {device_id}")

    if len(coordinators) == 1:
        return next(iter(coordinators.values()))

    raise HomeAssistantError("Multiple A. O. Smith entries are loaded; pass entry_id or device_id")


def _device_id_from_call(call: ServiceCall, coordinator: AOSmithCoordinator) -> str:
    """Return service device id from call data or config."""

    device_id = call.data.get(CONF_DEVICE_ID) or coordinator.client.configured_device_id
    if not device_id and coordinator.data and len(coordinator.data) == 1:
        device_id = next(iter(coordinator.data))
    if not device_id:
        raise HomeAssistantError("device_id is required when it is not configured")
    return str(device_id)


def _device_profile(coordinator: AOSmithCoordinator, device_id: str) -> tuple[str, str | None]:
    """Return productType and deviceType for service payloads."""

    device = coordinator.data.get(device_id) if coordinator.data else None
    raw = device.raw if device else {}
    return get_product_type(raw), get_device_type(raw)
