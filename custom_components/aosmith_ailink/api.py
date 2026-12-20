"""Cloud client for the A. O. Smith China AILink app."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
import inspect
import json as jsonlib
import logging
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import (
    ENDPOINT_DEVICE_CURR_INFO,
    ENDPOINT_DEVICE_LIST,
    ENDPOINT_FAMILY_INDEX,
    ENDPOINT_FAMILY_LIST,
    ENDPOINT_HOMEPAGE_V2,
    ENDPOINT_INVOKE,
    ENDPOINT_LOGIN,
    ENDPOINT_REALTIME,
    ENDPOINT_USER_DEVICE_LIST,
    QUICK_WASH_24H,
    QUICK_WASH_OFF,
    QUICK_WASH_ONE_KEY,
)
from .models import (
    AOSmithDevice,
    AOSmithDiscoveryResult,
    AOSmithFamily,
    ONLINE_STATE_KEYS,
    clean_str,
    coerce_online,
    lookup,
)

_LOGGER = logging.getLogger(__name__)

TokenUpdateCallback = Callable[[str], Awaitable[None] | None]

AUTH_ERROR_KEYWORDS = (
    "token",
    "未登录",
    "unauthorized",
    "expired",
    "invalid auth",
    "auth fail",
    "失效",
    "过期",
    "认证",
    "重新登录",
)

USER_ID_KEYS = ("userId", "user_id", "ownerUserId", "createUserId", "uid")
MOBILE_KEYS = ("currUserMobile", "userMobile", "mobile", "phone", "phoneNumber", "tel")
TOKEN_KEYS = ("accessToken", "access_token", "token", "userToken")


class AOSmithApiError(Exception):
    """Raised when the AILink cloud returns an error."""


class AOSmithConnectionError(AOSmithApiError):
    """Raised when the AILink cloud cannot be reached or returns an HTTP/transport error."""


class AOSmithAuthError(AOSmithApiError):
    """Raised when AILink cloud authentication or token validation fails."""


class AOSmithClient:
    """Async client for the A. O. Smith China AILink cloud APIs."""

    def __init__(
        self,
        session: ClientSession,
        base_url: str,
        *,
        username: str | None = None,
        password: str | None = None,
        access_token: str | None = None,
        family_id: str | None = None,
        mobile: str | None = None,
        user_id: str | None = None,
        device_id: str | None = None,
        timeout: int = 20,
        verify_ssl: bool = True,
        on_token_update: TokenUpdateCallback | None = None,
    ) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._username = clean_str(username)
        self._mobile = clean_str(mobile) or self._username
        self._password = password or None
        self._access_token = clean_str(access_token)
        self._family_id = clean_str(family_id)
        self._user_id = clean_str(user_id)
        self._device_id = clean_str(device_id)
        self._timeout = ClientTimeout(total=timeout)
        self._verify_ssl = verify_ssl
        self._on_token_update = on_token_update

    @property
    def access_token(self) -> str | None:
        """Return the current access token."""

        return self._access_token

    @property
    def configured_device_id(self) -> str | None:
        """Return the configured device id."""

        return self._device_id

    @property
    def family_id(self) -> str | None:
        """Return the configured or discovered family id."""

        return self._family_id

    @property
    def user_id(self) -> str | None:
        """Return the configured or discovered user id."""

        return self._user_id

    @property
    def mobile(self) -> str | None:
        """Return the configured or discovered mobile number."""

        return self._mobile

    @property
    def verify_ssl(self) -> bool:
        """Return whether SSL certificates are verified."""

        return self._verify_ssl

    async def _notify_token_update(self, token: str) -> None:
        """Invoke the optional token-persistence callback."""

        if not self._on_token_update:
            return
        try:
            result = self._on_token_update(token)
            if inspect.isawaitable(result):
                await result
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Failed to persist refreshed AILink access token: %s", err)

    async def async_login(self) -> dict[str, Any]:
        """Login with mobile/password if the account allows password login."""

        if not self._username or not self._password:
            raise AOSmithAuthError("username/password not configured")

        payload = {"mobile": self._username, "password": self._password}
        data = await self._request("POST", ENDPOINT_LOGIN, json=payload, auth=False)
        token = clean_str(_find_first_nested(data, TOKEN_KEYS))
        if not token:
            raise AOSmithAuthError("Login response did not contain an access token")

        previous_token = self._access_token
        self._access_token = token

        discovered_user_id = clean_str(_find_first_nested(data, USER_ID_KEYS))
        if discovered_user_id and not self._user_id:
            self._user_id = discovered_user_id

        discovered_mobile = clean_str(_find_first_nested(data, MOBILE_KEYS))
        if discovered_mobile and not self._mobile:
            self._mobile = discovered_mobile

        if token != previous_token:
            await self._notify_token_update(token)

        return data

    async def async_get_families(self) -> dict[str, Any]:
        """Fetch family information."""

        payload: dict[str, Any] = {}
        if self._user_id:
            payload["userId"] = self._user_id
        if self._mobile:
            payload["currUserMobile"] = self._mobile

        try:
            return await self._request("POST", ENDPOINT_FAMILY_LIST, json=payload)
        except AOSmithAuthError:
            raise
        except AOSmithApiError:
            return await self._request("POST", ENDPOINT_FAMILY_INDEX, json=payload)

    async def async_get_devices(
        self,
        *,
        family_id: str | None = None,
        filter_configured: bool = True,
    ) -> list[AOSmithDevice]:
        """Fetch and normalize devices."""

        effective_family_id = family_id if family_id is not None else self._family_id
        payload: dict[str, Any] = {}
        if effective_family_id:
            payload["familyId"] = effective_family_id

        endpoints = (
            (
                ENDPOINT_DEVICE_CURR_INFO,
                ENDPOINT_HOMEPAGE_V2,
                ENDPOINT_DEVICE_LIST,
                ENDPOINT_USER_DEVICE_LIST,
            )
            if self._device_id
            else (
                ENDPOINT_HOMEPAGE_V2,
                ENDPOINT_DEVICE_LIST,
                ENDPOINT_USER_DEVICE_LIST,
                ENDPOINT_DEVICE_CURR_INFO,
            )
        )

        errors: list[Exception] = []
        conn_errors: list[AOSmithConnectionError] = []
        for endpoint in endpoints:
            try:
                request_payload = dict(payload)
                if endpoint == ENDPOINT_DEVICE_CURR_INFO and self._device_id:
                    request_payload["deviceId"] = self._device_id
                data = await self._request("POST", endpoint, json=request_payload)
            except AOSmithAuthError:
                raise
            except AOSmithConnectionError as err:
                conn_errors.append(err)
                errors.append(err)
                continue
            except AOSmithApiError as err:
                errors.append(err)
                continue

            devices = _extract_devices(data)
            if effective_family_id:
                for dev in devices:
                    dev.raw.setdefault("familyId", effective_family_id)
            if filter_configured and self._device_id:
                devices = [dev for dev in devices if dev.device_id == self._device_id]
            if devices:
                return devices

        if errors:
            message = "; ".join(str(err) for err in errors)
            if len(conn_errors) == len(errors):
                raise AOSmithConnectionError(message)
            raise AOSmithApiError(message)
        return []

    async def async_discover_account(self) -> AOSmithDiscoveryResult:
        """Validate credentials and discover user_id, families, mobile, and devices."""

        login_data: dict[str, Any] | None = None
        if not self._access_token and self._username and self._password:
            login_data = await self.async_login()
        elif not self._access_token:
            raise AOSmithAuthError("Access token or username/password is required")

        user_id = self._user_id
        mobile = self._mobile or self._username
        if login_data:
            user_id = user_id or clean_str(_find_first_nested(login_data, USER_ID_KEYS))
            mobile = mobile or clean_str(_find_first_nested(login_data, MOBILE_KEYS))

        discovered_devices: dict[str, AOSmithDevice] = {}
        families: list[AOSmithFamily] = []
        conn_errors: list[AOSmithConnectionError] = []
        had_http_200_response = login_data is not None

        # When device_id is already known (e.g. reauth/reconfigure), validate directly
        # via getDeviceCurrInfo first instead of relying on parameterless family endpoints.
        if self._device_id:
            try:
                direct_devices = await self.async_get_devices(
                    family_id=self._family_id,
                    filter_configured=True,
                )
            except AOSmithAuthError:
                raise
            except AOSmithConnectionError as err:
                conn_errors.append(err)
            except AOSmithApiError:
                had_http_200_response = True
            else:
                had_http_200_response = True
                for device in direct_devices:
                    if self._family_id:
                        device.raw.setdefault("familyId", self._family_id)
                    discovered_devices.setdefault(device.device_id, device)
                    user_id = user_id or clean_str(lookup(device.raw, USER_ID_KEYS))
                    mobile = mobile or clean_str(lookup(device.raw, MOBILE_KEYS))

        if not discovered_devices or not self._family_id or not user_id:
            try:
                family_data = await self.async_get_families()
            except AOSmithAuthError:
                raise
            except AOSmithConnectionError as err:
                conn_errors.append(err)
            except AOSmithApiError:
                had_http_200_response = True
            else:
                had_http_200_response = True
                families = _extract_families(family_data)
                user_id = user_id or clean_str(_find_first_nested(family_data, USER_ID_KEYS))
                mobile = mobile or clean_str(_find_first_nested(family_data, MOBILE_KEYS))

        if not discovered_devices:
            target_family_ids: list[str | None] = [fam.family_id for fam in families]
            if self._family_id and self._family_id not in target_family_ids:
                target_family_ids.insert(0, self._family_id)
            if not target_family_ids:
                target_family_ids = [None]

            for fid in target_family_ids:
                try:
                    devices = await self.async_get_devices(
                        family_id=fid,
                        filter_configured=False,
                    )
                except AOSmithAuthError:
                    raise
                except AOSmithConnectionError as err:
                    conn_errors.append(err)
                    continue
                except AOSmithApiError:
                    had_http_200_response = True
                    continue
                had_http_200_response = True
                for device in devices:
                    if fid:
                        device.raw.setdefault("familyId", fid)
                    discovered_devices.setdefault(device.device_id, device)
                    user_id = user_id or clean_str(lookup(device.raw, USER_ID_KEYS))
                    mobile = mobile or clean_str(lookup(device.raw, MOBILE_KEYS))

        if not families and not discovered_devices and conn_errors and not had_http_200_response:
            raise AOSmithConnectionError("; ".join(str(err) for err in conn_errors))

        self._user_id = user_id
        self._mobile = mobile
        if not self._family_id and families:
            self._family_id = families[0].family_id

        return AOSmithDiscoveryResult(
            access_token=self._access_token,
            user_id=user_id,
            mobile=mobile,
            families=families,
            devices=list(discovered_devices.values()),
        )

    async def async_get_realtime(self, device_id: str) -> dict[str, Any]:
        """Ask the cloud for realtime data if the endpoint is enabled."""

        return await self._request(
            "POST",
            ENDPOINT_REALTIME,
            json={"deviceId": device_id, **({"familyId": self._family_id} if self._family_id else {})},
        )

    async def async_invoke_method(
        self,
        device_id: str,
        method: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a device service through /device/invokeMethod."""

        params_dict = dict(params or {})
        if "payLoad" in params_dict:
            payload = params_dict
            payload.setdefault("deviceId", device_id)
            payload.setdefault("familyId", self._family_id or "")
            payload.setdefault("userId", self._user_id or "")
            payload.setdefault("currUserMobile", self._mobile or "")
            payload.setdefault("commandSource", 1)
            payload.setdefault("appSource", 2)
        else:
            self._validate_command_context(device_id)
            input_data = params_dict.pop("inputData", params_dict)
            payload = self._build_service_payload(
                device_id,
                method,
                input_data,
                product_type=str(params_dict.pop("productType", "24")),
                device_type=params_dict.pop("deviceType", None),
                invoke_channel=params_dict.pop("invokeChannel", None),
            )
        return await self._request("POST", ENDPOINT_INVOKE, json=payload)

    async def async_set_water_temperature(
        self,
        device_id: str,
        temperature: int | float,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Set domestic hot-water target temperature."""

        return await self.async_invoke_method(
            device_id,
            "SetTemperature",
            {
                "productType": product_type,
                "deviceType": device_type,
                "inputData": {
                    "CommandValue": str(int(round(temperature))),
                    "CommandType": "0",
                },
            },
        )

    async def async_set_heating_temperature(
        self,
        device_id: str,
        temperature: int | float,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Set heating-water target temperature."""

        return await self.async_invoke_method(
            device_id,
            "SetTemperature",
            {
                "productType": product_type,
                "deviceType": device_type,
                "inputData": {
                    "CommandValue": str(int(round(temperature))),
                    "CommandType": "1",
                },
            },
        )

    async def async_set_heating_enabled(
        self,
        device_id: str,
        enabled: bool,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Turn the heating function on or off."""

        return await self.async_invoke_method(
            device_id,
            "SetHeatingOnOff",
            {
                "productType": product_type,
                "deviceType": device_type,
                "inputData": {"CommandValue": "1" if enabled else "0"},
            },
        )

    async def async_start_quick_wash(
        self,
        device_id: str,
        mode: str,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Start one-key or 24-hour quick wash."""

        if mode not in {QUICK_WASH_ONE_KEY, QUICK_WASH_24H}:
            raise AOSmithApiError(f"unsupported quick wash mode: {mode}")
        return await self.async_invoke_method(
            device_id,
            "SetCruiseOnOff",
            {
                "productType": product_type,
                "deviceType": device_type,
                "invokeChannel": "0",
                "inputData": {"CommandValue": "1" if mode == QUICK_WASH_ONE_KEY else "2"},
            },
        )

    async def async_stop_quick_wash(
        self,
        device_id: str,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Stop quick wash / cruise mode."""

        return await self.async_invoke_method(
            device_id,
            "SetCruiseOnOff",
            {
                "productType": product_type,
                "deviceType": device_type,
                "invokeChannel": "0",
                "inputData": {"CommandValue": "0"},
            },
        )

    async def async_set_quick_wash_mode(
        self,
        device_id: str,
        mode: str,
        *,
        product_type: str = "24",
        device_type: str | None = None,
    ) -> dict[str, Any]:
        """Set quick-wash cruise mode to 'off', 'one_key', or '24h'."""

        if mode == QUICK_WASH_OFF:
            return await self.async_stop_quick_wash(
                device_id,
                product_type=product_type,
                device_type=device_type,
            )
        return await self.async_start_quick_wash(
            device_id,
            mode,
            product_type=product_type,
            device_type=device_type,
        )

    def _build_service_payload(
        self,
        device_id: str,
        identifier: str,
        input_data: Mapping[str, Any],
        *,
        product_type: str = "24",
        device_type: str | None = None,
        invoke_channel: str | None = None,
    ) -> dict[str, Any]:
        """Build the nested payLoad format used by the Android app."""

        service: dict[str, Any] = {
            "identifier": identifier,
            "inputData": dict(input_data),
        }
        if invoke_channel is not None:
            service["invokeChannel"] = str(invoke_channel)
        service_payload = {
            "profile": {
                "deviceId": device_id,
                "productType": product_type,
                "deviceType": device_type or "",
            },
            "service": service,
        }
        return {
            "userId": self._user_id or "",
            "familyId": self._family_id or "",
            "deviceId": device_id,
            "currUserMobile": self._mobile or "",
            "commandSource": 1,
            "appSource": 2,
            "payLoad": jsonlib.dumps(service_payload, ensure_ascii=False, separators=(",", ":")),
        }

    def _validate_command_context(self, device_id: str) -> None:
        """Refuse to send app-style commands with missing identity fields."""

        missing = []
        if not self._user_id:
            missing.append("user_id")
        if not self._family_id:
            missing.append("family_id")
        if not device_id:
            missing.append("device_id")
        if not self._mobile:
            missing.append("mobile")
        if missing:
            raise AOSmithApiError(
                "Cannot send command because required config fields are missing: "
                + ", ".join(missing)
                + ". Reconfigure the integration and fill mobile/user_id/family_id/device_id."
            )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Mapping[str, Any] | None = None,
        auth: bool = True,
        retry: bool = False,
    ) -> dict[str, Any]:
        """Send a JSON request and normalize common response envelopes."""

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json;charset=UTF-8",
            "User-Agent": "AOSmartHome/2.3.1 HomeAssistant/aosmith_ailink",
        }
        if auth and self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"
            headers["accessToken"] = self._access_token
            headers["token"] = self._access_token

        url = f"{self._base_url}{path}"
        timeout_sec = self._timeout.total or 20
        try:
            async with asyncio.timeout(timeout_sec):
                response = await self._session.request(
                    method,
                    url,
                    headers=headers,
                    json=dict(json or {}),
                    ssl=self._verify_ssl,
                )
                text = await response.text()
                if response.status in (401, 403):
                    if auth and self._username and self._password and not retry:
                        _LOGGER.info(
                            "AILink access token expired (HTTP %s), attempting re-login",
                            response.status,
                        )
                        try:
                            await self.async_login()
                        except AOSmithApiError as login_err:
                            raise AOSmithAuthError(
                                f"Automatic re-login failed after HTTP {response.status}: {login_err}"
                            ) from login_err
                        return await self._request(method, path, json=json, auth=auth, retry=True)
                    raise AOSmithAuthError(f"{path} HTTP {response.status}: {text[:300]}")
                if response.status >= 400:
                    raise AOSmithConnectionError(f"{path} HTTP {response.status}: {text[:300]}")
                try:
                    data = await response.json(content_type=None)
                except ValueError as err:
                    raise AOSmithConnectionError(f"{path} returned non-JSON: {text[:300]}") from err
        except (TimeoutError, ClientError) as err:
            raise AOSmithConnectionError(f"{path} request failed: {err}") from err

        if not isinstance(data, dict):
            raise AOSmithConnectionError(
                f"{path} returned unexpected payload: {type(data).__name__}"
            )

        code = lookup(data, ("code", "status", "resultCode"), skip_empty=False)
        if code not in (None, 0, "0", 200, "200", True):
            message = str(
                lookup(data, ("message", "msg", "error", "errorMsg"), skip_empty=False) or data
            )
            is_auth_failure = path == ENDPOINT_LOGIN or _is_auth_error(code, message)
            if is_auth_failure:
                if auth and self._username and self._password and not retry:
                    _LOGGER.info(
                        "AILink token rejected (%s: %s), attempting re-login",
                        code,
                        message,
                    )
                    try:
                        await self.async_login()
                    except AOSmithApiError as login_err:
                        raise AOSmithAuthError(
                            f"Automatic re-login failed: {login_err}"
                        ) from login_err
                    return await self._request(method, path, json=json, auth=auth, retry=True)
                raise AOSmithAuthError(f"{path} returned {code}: {message}")
            raise AOSmithApiError(f"{path} returned {code}: {message}")

        _LOGGER.debug("AILink %s request succeeded", path)
        return data


def _is_auth_error(code: Any, message: str) -> bool:
    """Return True if a cloud business error indicates authentication failure."""

    if str(code).strip() in {"401", "403"}:
        return True
    lowered = message.lower()
    return any(keyword in lowered for keyword in AUTH_ERROR_KEYWORDS)


def _find_first_nested(data: Any, keys: tuple[str, ...]) -> Any:
    """Find the first matching key in a nested JSON structure."""

    if isinstance(data, Mapping):
        direct = lookup(data, keys)
        if direct is not None:
            return direct
        for value in data.values():
            found = _find_first_nested(value, keys)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find_first_nested(item, keys)
            if found is not None:
                return found
    return None


def _extract_families(data: Mapping[str, Any]) -> list[AOSmithFamily]:
    """Find family-like dictionaries in a nested API response."""

    families: dict[str, AOSmithFamily] = {}

    def walk(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item)
            return
        if isinstance(value, Mapping):
            family_id = clean_str(lookup(value, ("familyId", "family_id")))
            if not family_id and lookup(value, ("familyName", "homeName")):
                family_id = clean_str(lookup(value, ("id",)))
            if family_id:
                name = (
                    clean_str(lookup(value, ("familyName", "homeName", "name", "nickName")))
                    or family_id
                )
                families.setdefault(
                    family_id,
                    AOSmithFamily(family_id=family_id, name=name, raw=dict(value)),
                )
            for item in value.values():
                walk(item)

    walk(data.get("data", data))
    return list(families.values())


def _extract_devices(data: Mapping[str, Any]) -> list[AOSmithDevice]:
    """Find device-like dictionaries in a nested API response."""

    candidates: list[dict[str, Any]] = []

    def walk(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item)
            return
        if isinstance(value, Mapping):
            has_device_id = lookup(value, ("deviceId", "devId", "id", "g4Id")) is not None
            has_device_hint = (
                lookup(value, ("deviceName", "name", "productName", "modelName")) is not None
                or lookup(value, ONLINE_STATE_KEYS) is not None
                or lookup(value, ("productModel", "productMajorClassCode")) is not None
                or isinstance(value.get("appDeviceStatusInfoEntity"), Mapping)
                or isinstance(value.get("statusInfo"), (str, Mapping))
            )
            if has_device_id and has_device_hint:
                candidates.append(dict(value))
            for item in value.values():
                walk(item)

    walk(data.get("data", data))

    devices: dict[str, AOSmithDevice] = {}
    for raw in candidates:
        device_id = clean_str(lookup(raw, ("deviceId", "devId", "id", "g4Id")))
        if not device_id:
            continue
        merged_raw = _merge_status_payload(raw)
        name = (
            clean_str(lookup(merged_raw, ("deviceName", "name", "productName", "nickName")))
            or device_id
        )
        model = clean_str(
            lookup(
                merged_raw,
                ("deviceModel", "model", "modelName", "productModel", "productName", "productId"),
            )
        )
        online_value = lookup(raw, ONLINE_STATE_KEYS)
        if online_value is None and isinstance(raw.get("appDeviceStatusInfoEntity"), Mapping):
            online_value = lookup(raw["appDeviceStatusInfoEntity"], ONLINE_STATE_KEYS)
        devices[device_id] = AOSmithDevice(
            device_id=device_id,
            name=name,
            model=model,
            online=coerce_online(online_value),
            raw=merged_raw,
        )
    return list(devices.values())


def _merge_status_payload(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Flatten statusInfo.profile and all statusInfo.events[*].outputData into raw."""

    merged = dict(raw)
    status_info = raw.get("statusInfo")
    status_entity = raw.get("appDeviceStatusInfoEntity")
    if not status_info and isinstance(status_entity, Mapping):
        status_info = status_entity.get("statusInfo")
        merged.update(
            {f"status_{key}": value for key, value in status_entity.items() if key != "statusInfo"}
        )

    status: Mapping[str, Any] | None = None
    if isinstance(status_info, str) and status_info.strip():
        try:
            parsed = jsonlib.loads(status_info)
        except ValueError:
            return merged
        if isinstance(parsed, Mapping):
            status = parsed
    elif isinstance(status_info, Mapping):
        status = status_info

    if not status:
        return merged

    profile = status.get("profile")
    if isinstance(profile, Mapping):
        merged.update({f"profile_{key}": value for key, value in profile.items()})
        for key, value in profile.items():
            merged.setdefault(key, value)

    events = status.get("events")
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, Mapping):
                continue
            output_data = event.get("outputData")
            if isinstance(output_data, Mapping):
                merged.update(output_data)

    return merged
