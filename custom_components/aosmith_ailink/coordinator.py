"""Data coordinator for A. O. Smith AILink."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
import inspect
import logging
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AOSmithApiError, AOSmithAuthError, AOSmithClient
from .const import (
    DEFAULT_COMMAND_REFRESH_DELAY,
    DEFAULT_OPTIMISTIC_DURATION,
)
from .models import AOSmithDevice, build_optimistic_updates, values_match

_LOGGER = logging.getLogger(__name__)

REALTIME_BASE_BACKOFF_SECONDS = 300.0
REALTIME_MAX_BACKOFF_SECONDS = 3600.0


class AOSmithCoordinator(DataUpdateCoordinator[dict[str, AOSmithDevice]]):
    """Fetch AILink device data with targeted optimistic caching and debounced refresh."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: AOSmithClient,
        scan_interval: int,
        *,
        config_entry: ConfigEntry | None = None,
        refresh_delay: float = DEFAULT_COMMAND_REFRESH_DELAY,
    ) -> None:
        kwargs: dict[str, Any] = {
            "name": "A. O. Smith AILink",
            "update_interval": timedelta(seconds=scan_interval),
        }
        if config_entry is not None and "config_entry" in inspect.signature(
            DataUpdateCoordinator.__init__
        ).parameters:
            kwargs["config_entry"] = config_entry

        super().__init__(hass, _LOGGER, **kwargs)
        self.client = client
        self.last_raw_realtime: dict[str, dict[str, Any]] = {}
        self._optimistic_updates: dict[str, dict[str, tuple[Any, float]]] = {}
        self._pending_refresh_cancel: CALLBACK_TYPE | None = None
        self._refresh_delay = refresh_delay
        self._realtime_failures: dict[str, int] = {}
        self._realtime_retry_after: dict[str, float] = {}

    def async_update_device_cache(
        self,
        device_id: str,
        updates: dict[str, Any],
        duration: float = DEFAULT_OPTIMISTIC_DURATION,
    ) -> None:
        """Optimistically update specific raw keys for a device and notify entities."""

        device = self.data.get(device_id) if self.data else None
        if not device or not updates:
            return

        expires = monotonic() + duration
        device_optimistic = self._optimistic_updates.setdefault(device_id, {})
        for key, value in updates.items():
            device_optimistic[key] = (value, expires)

        merged = dict(device.raw)
        merged.update(updates)
        self.data[device_id] = AOSmithDevice(
            device_id=device.device_id,
            name=device.name,
            model=device.model,
            online=device.online,
            raw=merged,
        )
        self.async_update_listeners()

    def async_update_device_fields(
        self,
        device_id: str,
        candidate_keys: Sequence[str],
        value: Any,
        *,
        fallback_key: str | None = None,
        duration: float = DEFAULT_OPTIMISTIC_DURATION,
    ) -> dict[str, Any]:
        """Optimistically update only keys actually present on the device (or one fallback key)."""

        device = self.data.get(device_id) if self.data else None
        if not device:
            return {}

        updates = build_optimistic_updates(
            device.raw,
            candidate_keys,
            value,
            fallback=fallback_key,
        )
        self.async_update_device_cache(device_id, updates, duration=duration)
        return updates

    @callback
    def async_schedule_refresh(self, delay: float | None = None) -> None:
        """Schedule a debounced cloud verification refresh after a control command."""

        self.async_cancel_scheduled_refresh()
        effective_delay = self._refresh_delay if delay is None else max(0.0, delay)

        @callback
        def _handle_delayed_refresh(_now: datetime | None = None) -> None:
            self._pending_refresh_cancel = None
            self.hass.async_create_task(self.async_request_refresh())

        self._pending_refresh_cancel = async_call_later(
            self.hass,
            effective_delay,
            _handle_delayed_refresh,
        )

    @callback
    def async_cancel_scheduled_refresh(self) -> None:
        """Cancel any pending debounced refresh timer."""

        if self._pending_refresh_cancel is not None:
            self._pending_refresh_cancel()
            self._pending_refresh_cancel = None

    def _apply_optimistic_overrides(
        self,
        device_id: str,
        raw: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply active optimistic overrides until cloud state catches up or TTL expires."""

        device_optimistic = self._optimistic_updates.get(device_id)
        if not device_optimistic:
            return raw

        now = monotonic()
        merged = dict(raw)
        expired_keys: list[str] = []

        for key, (opt_val, expires) in device_optimistic.items():
            if now >= expires:
                expired_keys.append(key)
                continue
            if key in raw and values_match(raw.get(key), opt_val):
                expired_keys.append(key)
            else:
                merged[key] = opt_val

        for key in expired_keys:
            device_optimistic.pop(key, None)
        if not device_optimistic:
            self._optimistic_updates.pop(device_id, None)

        return merged

    async def _async_fetch_realtime(self, device_id: str) -> dict[str, Any] | None:
        """Fetch realtime device data with exponential backoff on unsupported endpoints."""

        now = monotonic()
        retry_after = self._realtime_retry_after.get(device_id, 0.0)
        if now < retry_after:
            return None

        try:
            realtime = await self.client.async_get_realtime(device_id)
        except AOSmithAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except AOSmithApiError as err:
            failures = self._realtime_failures.get(device_id, 0) + 1
            self._realtime_failures[device_id] = failures
            backoff = min(
                REALTIME_MAX_BACKOFF_SECONDS,
                REALTIME_BASE_BACKOFF_SECONDS * (2 ** (failures - 1)),
            )
            self._realtime_retry_after[device_id] = now + backoff
            _LOGGER.debug(
                "Realtime endpoint unavailable for %s (failure #%s, backing off %.0fs): %s",
                device_id,
                failures,
                backoff,
                err,
            )
            return None

        self._realtime_failures.pop(device_id, None)
        self._realtime_retry_after.pop(device_id, None)
        self.last_raw_realtime[device_id] = realtime
        return realtime

    async def _async_update_data(self) -> dict[str, AOSmithDevice]:
        try:
            devices = await self.client.async_get_devices()
        except AOSmithAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except AOSmithApiError as err:
            raise UpdateFailed(str(err)) from err

        result: dict[str, AOSmithDevice] = {}
        for device in devices:
            merged = dict(device.raw)
            realtime = await self._async_fetch_realtime(device.device_id)
            if realtime and isinstance(realtime.get("data"), dict):
                merged.update(realtime["data"])

            merged = self._apply_optimistic_overrides(device.device_id, merged)
            result[device.device_id] = AOSmithDevice(
                device_id=device.device_id,
                name=device.name,
                model=device.model,
                online=device.online,
                raw=merged,
            )
        return result
