"""Unit tests for the A. O. Smith AILink async cloud client."""

from __future__ import annotations

import json
from typing import Any

import pytest

from custom_components.aosmith_ailink.api import (
    AOSmithApiError,
    AOSmithAuthError,
    AOSmithClient,
    AOSmithConnectionError,
    _extract_devices,
    _merge_status_payload,
)
from custom_components.aosmith_ailink.const import (
    ENDPOINT_DEVICE_CURR_INFO,
    ENDPOINT_DEVICE_LIST,
    ENDPOINT_FAMILY_LIST,
    ENDPOINT_HOMEPAGE_V2,
    ENDPOINT_INVOKE,
    ENDPOINT_LOGIN,
)


class FakeResponse:
    """Minimal aiohttp response mock."""

    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        self._body = body

    async def text(self) -> str:
        if isinstance(self._body, str):
            return self._body
        return json.dumps(self._body, ensure_ascii=False)

    async def json(self, content_type: Any = None) -> Any:
        if isinstance(self._body, str):
            return json.loads(self._body)
        return self._body


class FakeSession:
    """Scripted HTTP session recording requests and replaying responses."""

    def __init__(self, responder) -> None:
        self._responder = responder
        self.calls: list[dict[str, Any]] = []

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
        ssl: bool,
    ) -> FakeResponse:
        call = {
            "method": method,
            "url": url,
            "headers": dict(headers),
            "json": dict(json),
            "ssl": ssl,
        }
        self.calls.append(call)
        return self._responder(call)


def test_merge_status_payload_merges_all_events() -> None:
    status_info = json.dumps(
        {
            "profile": {"deviceId": "dev-1", "productType": "24", "deviceType": "LL1GBQ24-E10"},
            "events": [
                {"outputData": {"waterTEMP": "45", "pressureValue": "15"}},
                {"outputData": {"centralHeating": "1", "fireState": "1"}},
                {"outputData": {"COStatus": "0", "faultCode": "0"}},
            ],
        }
    )
    merged = _merge_status_payload({"deviceId": "dev-1", "statusInfo": status_info})
    assert merged["waterTEMP"] == "45"
    assert merged["centralHeating"] == "1"
    assert merged["fireState"] == "1"
    assert merged["COStatus"] == "0"
    assert merged["profile_deviceType"] == "LL1GBQ24-E10"


def test_extract_devices_ignores_generic_status_for_online() -> None:
    payload = {
        "code": 0,
        "data": [
            {
                "deviceId": "dev-1",
                "deviceName": "Kitchen Boiler",
                "productModel": "LL1GBQ24-E10",
                # Generic business status=0 must NOT be misinterpreted as offline!
                "status": "0",
            },
            {
                "deviceId": "dev-2",
                "deviceName": "Balcony Boiler",
                "productModel": "LL1GBQ24-E10",
                "isOnline": 0,
            },
            {
                "deviceId": "dev-3",
                "deviceName": "Living Boiler",
                "productModel": "LL1GBQ24-E10",
                "netState": "1",
            },
        ],
    }
    devices = {d.device_id: d for d in _extract_devices(payload)}
    assert devices["dev-1"].online is None
    assert devices["dev-2"].online is False
    assert devices["dev-3"].online is True


async def test_auto_relogin_persists_new_token_and_retries() -> None:
    persisted_tokens: list[str] = []
    attempt_counter = {"devices": 0}

    def responder(call: dict[str, Any]) -> FakeResponse:
        if call["url"].endswith(ENDPOINT_LOGIN):
            return FakeResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "accessToken": "fresh-token-123",
                        "userId": "u-999",
                        "mobile": "13800138000",
                    },
                },
            )
        if call["url"].endswith(ENDPOINT_HOMEPAGE_V2):
            attempt_counter["devices"] += 1
            if attempt_counter["devices"] == 1:
                return FakeResponse(401, {"code": 401, "message": "token expired"})
            assert call["headers"]["accessToken"] == "fresh-token-123"
            return FakeResponse(
                200,
                {
                    "code": 0,
                    "data": [
                        {
                            "deviceId": "dev-1",
                            "deviceName": "My Boiler",
                            "online": True,
                        }
                    ],
                },
            )
        return FakeResponse(404, {"code": 404, "message": "not found"})

    session = FakeSession(responder)
    client = AOSmithClient(
        session,
        "https://ailink-api.hotwater.com.cn",
        username="13800138000",
        password="secret",
        access_token="expired-token",
        on_token_update=persisted_tokens.append,
    )
    devices = await client.async_get_devices(filter_configured=False)
    assert len(devices) == 1
    assert devices[0].device_id == "dev-1"
    assert client.access_token == "fresh-token-123"
    assert persisted_tokens == ["fresh-token-123"]


async def test_token_rejection_without_password_raises_auth_error() -> None:
    def responder(call: dict[str, Any]) -> FakeResponse:
        return FakeResponse(200, {"code": 401, "message": "用户未登录或token失效"})

    client = AOSmithClient(
        FakeSession(responder),
        "https://ailink-api.hotwater.com.cn",
        access_token="stale-token",
    )
    with pytest.raises(AOSmithAuthError):
        await client.async_get_devices()


async def test_discover_account_extracts_family_user_and_devices() -> None:
    def responder(call: dict[str, Any]) -> FakeResponse:
        if call["url"].endswith(ENDPOINT_FAMILY_LIST):
            return FakeResponse(
                200,
                {
                    "code": 0,
                    "data": [
                        {
                            "familyId": "fam-100",
                            "familyName": "My Home",
                            "ownerUserId": "user-200",
                            "mobile": "13900139000",
                        }
                    ],
                },
            )
        if call["url"].endswith(ENDPOINT_HOMEPAGE_V2):
            return FakeResponse(
                200,
                {
                    "code": 0,
                    "data": [
                        {
                            "deviceId": "boiler-01",
                            "deviceName": "A. O. Smith Boiler",
                            "productModel": "LL1GBQ24-E10",
                            "online": 1,
                        }
                    ],
                },
            )
        return FakeResponse(200, {"code": 0, "data": []})

    client = AOSmithClient(
        FakeSession(responder),
        "https://ailink-api.hotwater.com.cn",
        access_token="valid-token",
    )
    result = await client.async_discover_account()
    assert result.user_id == "user-200"
    assert result.mobile == "13900139000"
    assert len(result.families) == 1
    assert result.families[0].family_id == "fam-100"
    assert len(result.devices) == 1
    assert result.devices[0].device_id == "boiler-01"
    assert result.devices[0].raw["familyId"] == "fam-100"


async def test_quick_wash_and_temperature_command_payloads() -> None:
    captured: list[dict[str, Any]] = []

    def responder(call: dict[str, Any]) -> FakeResponse:
        captured.append(call["json"])
        return FakeResponse(200, {"code": 0, "data": {}})

    client = AOSmithClient(
        FakeSession(responder),
        "https://ailink-api.hotwater.com.cn",
        access_token="tok",
        user_id="u1",
        family_id="f1",
        mobile="13800138000",
        device_id="d1",
    )

    await client.async_set_quick_wash_mode("d1", "one_key", device_type="LL1GBQ24-E10")
    await client.async_set_quick_wash_mode("d1", "off", device_type="LL1GBQ24-E10")
    await client.async_set_water_temperature("d1", 46.4, device_type="LL1GBQ24-E10")

    p1 = json.loads(captured[0]["payLoad"])
    p2 = json.loads(captured[1]["payLoad"])
    p3 = json.loads(captured[2]["payLoad"])
    assert p1["service"]["identifier"] == "SetCruiseOnOff"
    assert p1["service"]["inputData"]["CommandValue"] == "1"
    assert p2["service"]["inputData"]["CommandValue"] == "0"
    assert p3["service"]["identifier"] == "SetTemperature"
    assert p3["service"]["inputData"] == {"CommandValue": "46", "CommandType": "0"}

    with pytest.raises(AOSmithApiError):
        await client.async_set_quick_wash_mode("d1", "invalid")


async def test_connection_error_vs_business_error_in_discovery() -> None:
    # 1. HTTP 500 raises AOSmithConnectionError during discovery
    client_500 = AOSmithClient(
        FakeSession(lambda call: FakeResponse(500, "Internal Server Error")),
        "https://ailink-api.hotwater.com.cn",
        access_token="valid-token",
    )
    with pytest.raises(AOSmithConnectionError):
        await client_500.async_discover_account()

    # 2. HTTP 200 business error (missing familyId/userId) degrades gracefully to empty discovery
    client_biz = AOSmithClient(
        FakeSession(lambda call: FakeResponse(200, {"code": 5001, "message": "familyId required"})),
        "https://ailink-api.hotwater.com.cn",
        access_token="valid-token",
    )
    result = await client_biz.async_discover_account()
    assert result.access_token == "valid-token"
    assert result.families == []
    assert result.devices == []


async def test_get_families_passes_user_context_and_known_device_prefers_curr_info() -> None:
    def responder(call: dict[str, Any]) -> FakeResponse:
        if call["url"].endswith(ENDPOINT_FAMILY_LIST):
            return FakeResponse(200, {"code": 0, "data": [{"familyId": "fam-1", "familyName": "Home"}]})
        if call["url"].endswith(ENDPOINT_DEVICE_CURR_INFO):
            return FakeResponse(
                200,
                {
                    "code": 0,
                    "data": [
                        {
                            "deviceId": "dev-42",
                            "deviceName": "Verified Boiler",
                            "online": 1,
                        }
                    ],
                },
            )
        return FakeResponse(500, "should not hit fallback")

    session = FakeSession(responder)
    client = AOSmithClient(
        session,
        "https://ailink-api.hotwater.com.cn",
        access_token="tok",
        user_id="u-42",
        mobile="13800138000",
        family_id="fam-1",
        device_id="dev-42",
    )

    await client.async_get_families()
    assert session.calls[0]["json"] == {"userId": "u-42", "currUserMobile": "13800138000"}

    session.calls.clear()
    discovered = await client.async_discover_account()
    assert len(discovered.devices) == 1
    assert discovered.devices[0].device_id == "dev-42"
    assert session.calls[0]["url"].endswith(ENDPOINT_DEVICE_CURR_INFO)
    assert session.calls[0]["json"] == {"familyId": "fam-1", "deviceId": "dev-42"}
