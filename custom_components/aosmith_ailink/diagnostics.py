"""Diagnostics support for A. O. Smith AILink with automatic PII redaction."""

from __future__ import annotations

from collections.abc import Mapping
import json as jsonlib
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ACCESS_TOKEN,
    CONF_DEVICE_ID,
    CONF_FAMILY_ID,
    CONF_MOBILE,
    CONF_REFRESH_TOKEN,
    CONF_USER_ID,
    DOMAIN,
)
from .coordinator import AOSmithCoordinator

TO_REDACT: set[str] = {
    CONF_ACCESS_TOKEN,
    CONF_REFRESH_TOKEN,
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_MOBILE,
    CONF_USER_ID,
    CONF_FAMILY_ID,
    CONF_DEVICE_ID,
    "accessToken",
    "refreshToken",
    "token",
    "userToken",
    "haxPassWord",
    "currUserMobile",
    "userMobile",
    "phone",
    "phoneNumber",
    "tel",
    "userId",
    "ownerUserId",
    "createUserId",
    "uid",
    "familyId",
    "deviceId",
    "devId",
    "profile_deviceId",
    "g4Id",
    "sn",
    "deviceSn",
    "serialNumber",
    "mac",
    "wifiMac",
    "ip",
    "address",
    "latitude",
    "longitude",
    "lat",
    "lng",
}

TO_REDACT_LOWER = frozenset(key.lower() for key in TO_REDACT)


def _deep_sanitize(value: Any) -> Any:
    """Recursively redact sensitive keys, including JSON strings such as statusInfo."""

    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if key_str.lower() in TO_REDACT_LOWER:
                sanitized[key_str] = REDACTED
            elif key_str.lower() == "statusinfo" and isinstance(item, str) and item.strip():
                try:
                    parsed = jsonlib.loads(item)
                except ValueError:
                    sanitized[key_str] = item
                else:
                    sanitized[key_str] = _deep_sanitize(parsed)
            else:
                sanitized[key_str] = _deep_sanitize(item)
        return sanitized
    if isinstance(value, list):
        return [_deep_sanitize(item) for item in value]
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return sanitized diagnostics for a config entry."""

    coordinator: AOSmithCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    devices_payload: list[dict[str, Any]] = []

    if coordinator and coordinator.data:
        for index, device in enumerate(coordinator.data.values()):
            realtime = coordinator.last_raw_realtime.get(device.device_id)
            devices_payload.append(
                {
                    "index": index,
                    "device_id": REDACTED,
                    "name": device.name,
                    "model": device.model,
                    "online": device.online,
                    "raw": _deep_sanitize(async_redact_data(device.raw, TO_REDACT)),
                    "realtime": (
                        _deep_sanitize(async_redact_data(realtime, TO_REDACT))
                        if realtime is not None
                        else None
                    ),
                }
            )

    return {
        "entry": {
            "title": entry.title,
            "data": _deep_sanitize(async_redact_data(dict(entry.data), TO_REDACT)),
            "options": _deep_sanitize(async_redact_data(dict(entry.options), TO_REDACT)),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success if coordinator else None,
            "device_count": len(devices_payload),
        },
        "devices": devices_payload,
    }
