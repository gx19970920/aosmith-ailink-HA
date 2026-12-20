"""Unit tests for config flow, options flow, reauth, and reconfigure."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.aosmith_ailink import resolve_access_token
from custom_components.aosmith_ailink.api import (
    AOSmithApiError,
    AOSmithAuthError,
    AOSmithConnectionError,
)
from custom_components.aosmith_ailink.config_flow import (
    AOSmithConfigFlow,
    AOSmithOptionsFlow,
)
from custom_components.aosmith_ailink.const import (
    CONF_ACCESS_TOKEN,
    CONF_BASE_URL,
    CONF_DEVICE_ID,
    CONF_FAMILY_ID,
    CONF_MOBILE,
    CONF_USER_ID,
    CONF_VERIFY_SSL,
    DEFAULT_BASE_URL,
    DOMAIN,
)
from custom_components.aosmith_ailink.models import (
    AOSmithDevice,
    AOSmithDiscoveryResult,
    AOSmithFamily,
)


def _make_flow(
    hass: HomeAssistant,
    discovery: AOSmithDiscoveryResult | Exception,
    manual_devices: list[AOSmithDevice] | Exception | None = None,
) -> AOSmithConfigFlow:
    flow = AOSmithConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow._captured_validate_kwargs: list[dict[str, Any]] = []  # type: ignore[attr-defined]
    flow._captured_manual_kwargs: list[dict[str, Any]] = []  # type: ignore[attr-defined]

    async def _fake_validate(**kwargs: Any) -> AOSmithDiscoveryResult:
        flow._captured_validate_kwargs.append(dict(kwargs))  # type: ignore[attr-defined]
        if isinstance(discovery, Exception):
            raise discovery
        return discovery

    async def _fake_manual(**kwargs: Any) -> list[AOSmithDevice]:
        flow._captured_manual_kwargs.append(dict(kwargs))  # type: ignore[attr-defined]
        if isinstance(manual_devices, Exception):
            raise manual_devices
        return list(manual_devices or [])

    flow._async_validate_and_discover = _fake_validate  # type: ignore[method-assign]
    flow._async_validate_manual_device = _fake_manual  # type: ignore[method-assign]
    return flow


async def test_two_step_user_flow_with_auto_discovery() -> None:
    hass = HomeAssistant()
    discovery = AOSmithDiscoveryResult(
        access_token="token-abc",
        user_id="user-1",
        mobile="13800138000",
        families=[AOSmithFamily(family_id="fam-1", name="Home")],
        devices=[
            AOSmithDevice(
                device_id="dev-100",
                name="Kitchen Boiler",
                model="LL1GBQ24-E10",
                online=True,
                raw={"familyId": "fam-1"},
            )
        ],
    )
    flow = _make_flow(hass, discovery)

    step1 = await flow.async_step_user(
        {
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "token-abc",
            CONF_VERIFY_SSL: True,
        }
    )
    assert step1["type"] == "form"
    assert step1["step_id"] == "device"
    assert step1["description_placeholders"] == {"discovered_count": "1"}

    step2 = await flow.async_step_device(
        {
            CONF_DEVICE_ID: "dev-100",
            CONF_MOBILE: "",
            CONF_USER_ID: "",
            CONF_FAMILY_ID: "",
            CONF_SCAN_INTERVAL: 45,
        }
    )
    assert step2["type"] == "create_entry"
    assert step2["title"] == "Kitchen Boiler"
    assert step2["data"][CONF_DEVICE_ID] == "dev-100"
    assert step2["data"][CONF_FAMILY_ID] == "fam-1"
    assert step2["data"][CONF_USER_ID] == "user-1"
    assert step2["data"][CONF_MOBILE] == "13800138000"
    assert step2["data"][CONF_ACCESS_TOKEN] == "token-abc"
    assert step2["data"][CONF_SCAN_INTERVAL] == 45


async def test_user_flow_validation_and_error_handling() -> None:
    hass = HomeAssistant()
    flow = _make_flow(hass, AOSmithAuthError("bad token"))

    bad_url = await flow.async_step_user({CONF_BASE_URL: "ftp://bad", CONF_ACCESS_TOKEN: "tok"})
    assert bad_url["errors"][CONF_BASE_URL] == "invalid_url"

    missing_auth = await flow.async_step_user({CONF_BASE_URL: DEFAULT_BASE_URL})
    assert missing_auth["errors"]["base"] == "auth_required"

    auth_fail = await flow.async_step_user(
        {CONF_BASE_URL: DEFAULT_BASE_URL, CONF_ACCESS_TOKEN: "bad"}
    )
    assert auth_fail["errors"]["base"] == "invalid_auth"

    flow_conn = _make_flow(hass, AOSmithConnectionError("timeout"))
    conn_fail = await flow_conn.async_step_user(
        {CONF_BASE_URL: DEFAULT_BASE_URL, CONF_ACCESS_TOKEN: "tok"}
    )
    assert conn_fail["errors"]["base"] == "cannot_connect"

    # Non-connection HTTP 200 business error falls through gracefully to Step 2 manual entry.
    flow_biz = _make_flow(hass, AOSmithApiError("familyId required"))
    step2_form = await flow_biz.async_step_user(
        {CONF_BASE_URL: DEFAULT_BASE_URL, CONF_ACCESS_TOKEN: "tok"}
    )
    assert step2_form["type"] == "form"
    assert step2_form["step_id"] == "device"
    assert step2_form["description_placeholders"] == {"discovered_count": "0"}


async def test_options_flow_uses_readonly_config_entry_and_preserves_blank_token() -> None:
    entry = ConfigEntry(
        entry_id="entry-1",
        data={
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "original-secret-token",
            CONF_SCAN_INTERVAL: 60,
            CONF_VERIFY_SSL: True,
        },
        options={},
    )
    # Must instantiate without assigning self.config_entry (which raises AttributeError on HA 2024.12+).
    options_flow = AOSmithConfigFlow.async_get_options_flow(entry)
    assert isinstance(options_flow, AOSmithOptionsFlow)
    options_flow._config_entry = entry  # simulated by HA runtime

    form = await options_flow.async_step_init()
    assert form["type"] == "form"
    assert form["step_id"] == "init"

    # Submitting blank access_token while changing scan_interval must NOT erase the token!
    result = await options_flow.async_step_init(
        {
            CONF_SCAN_INTERVAL: 30,
            CONF_ACCESS_TOKEN: "",
            CONF_VERIFY_SSL: True,
        }
    )
    assert result["type"] == "create_entry"
    assert CONF_ACCESS_TOKEN not in result["data"]
    assert result["data"][CONF_SCAN_INTERVAL] == 30

    entry.options = result["data"]
    assert resolve_access_token(entry) == "original-secret-token"

    # Submitting a new non-empty token updates it cleanly.
    result2 = await options_flow.async_step_init(
        {
            CONF_SCAN_INTERVAL: 30,
            CONF_ACCESS_TOKEN: "  new-token-999  ",
            CONF_VERIFY_SSL: False,
        }
    )
    entry.options = result2["data"]
    assert resolve_access_token(entry) == "new-token-999"
    assert entry.options[CONF_VERIFY_SSL] is False


async def test_reauth_and_reconfigure_flows() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="entry-reauth",
        unique_id=f"{DOMAIN}_dev-1",
        data={
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "expired-token",
            CONF_USERNAME: "13800138000",
            CONF_PASSWORD: "old-password",
            CONF_MOBILE: "13800138000",
            CONF_USER_ID: "u-1",
            CONF_FAMILY_ID: "f-1",
            CONF_DEVICE_ID: "dev-1",
            CONF_SCAN_INTERVAL: 60,
            CONF_VERIFY_SSL: True,
        },
        options={CONF_ACCESS_TOKEN: "stale-option-token"},
    )
    hass.config_entries.add_entry(entry)

    # Reauth flow
    reauth_flow = _make_flow(
        hass,
        AOSmithDiscoveryResult(access_token="refreshed-token", user_id="u-1", mobile="13800138000"),
    )
    reauth_flow.context = {"entry_id": entry.entry_id}
    form = await reauth_flow.async_step_reauth(entry.data)
    assert form["step_id"] == "reauth_confirm"

    done = await reauth_flow.async_step_reauth_confirm({CONF_ACCESS_TOKEN: "refreshed-token"})
    assert done == {"type": "abort", "reason": "reauth_successful"}
    assert reauth_flow._captured_validate_kwargs[0]["device_id"] == "dev-1"  # type: ignore[attr-defined]
    assert entry.data[CONF_ACCESS_TOKEN] == "refreshed-token"
    assert CONF_ACCESS_TOKEN not in entry.options
    assert entry.entry_id in hass.config_entries.reloaded

    # Reconfigure flow keeping blank token & password
    reconf_flow = _make_flow(
        hass,
        AOSmithDiscoveryResult(access_token="refreshed-token", user_id="u-1", mobile="13800138000"),
    )
    reconf_flow.context = {"entry_id": entry.entry_id}
    r_form = await reconf_flow.async_step_reconfigure()
    assert r_form["step_id"] == "reconfigure"

    r_done = await reconf_flow.async_step_reconfigure(
        {
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "",
            CONF_MOBILE: "13800138000",
            CONF_USERNAME: "13800138000",
            CONF_PASSWORD: "",
            CONF_USER_ID: "u-1",
            CONF_FAMILY_ID: "f-1",
            CONF_DEVICE_ID: "dev-1",
            CONF_SCAN_INTERVAL: 120,
            CONF_VERIFY_SSL: True,
        }
    )
    assert r_done == {"type": "abort", "reason": "reconfigure_successful"}
    assert reconf_flow._captured_validate_kwargs[0]["device_id"] == "dev-1"  # type: ignore[attr-defined]
    assert entry.data[CONF_ACCESS_TOKEN] == "refreshed-token"
    assert entry.data[CONF_PASSWORD] == "old-password"
    assert entry.data[CONF_SCAN_INTERVAL] == 120


async def test_user_flow_manual_fallback_when_no_devices_discovered() -> None:
    hass = HomeAssistant()
    discovery = AOSmithDiscoveryResult(
        access_token="token-manual",
        user_id=None,
        mobile=None,
        families=[],
        devices=[],
    )
    validated_device = AOSmithDevice(
        device_id="manual-dev-9",
        name="Manual Boiler",
        model="LL1GBQ24-E10",
        online=True,
        raw={"familyId": "f-manual"},
    )
    flow = _make_flow(hass, discovery, manual_devices=[validated_device])

    step1 = await flow.async_step_user(
        {
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "token-manual",
            CONF_VERIFY_SSL: True,
        }
    )
    assert step1["step_id"] == "device"
    assert step1["description_placeholders"] == {"discovered_count": "0"}

    missing_dev = await flow.async_step_device({CONF_DEVICE_ID: "  "})
    assert missing_dev["errors"][CONF_DEVICE_ID] == "device_required"

    created = await flow.async_step_device(
        {
            CONF_DEVICE_ID: "manual-dev-9",
            CONF_MOBILE: "13700137000",
            CONF_USER_ID: "u-manual",
            CONF_FAMILY_ID: "f-manual",
            CONF_SCAN_INTERVAL: 60,
        }
    )
    assert created["type"] == "create_entry"
    assert created["title"] == "Manual Boiler"
    assert flow._captured_manual_kwargs[0]["device_id"] == "manual-dev-9"  # type: ignore[attr-defined]
    assert flow._captured_manual_kwargs[0]["family_id"] == "f-manual"  # type: ignore[attr-defined]
    assert created["data"][CONF_DEVICE_ID] == "manual-dev-9"
    assert created["data"][CONF_USER_ID] == "u-manual"
    assert created["data"][CONF_FAMILY_ID] == "f-manual"
    assert created["data"][CONF_MOBILE] == "13700137000"

    # Manual validation error is surfaced cleanly on Step 2.
    flow_fail = _make_flow(hass, discovery, manual_devices=AOSmithConnectionError("unreachable"))
    await flow_fail.async_step_user(
        {CONF_BASE_URL: DEFAULT_BASE_URL, CONF_ACCESS_TOKEN: "token-manual"}
    )
    failed_step2 = await flow_fail.async_step_device(
        {CONF_DEVICE_ID: "manual-dev-9", CONF_FAMILY_ID: "f-manual"}
    )
    assert failed_step2["type"] == "form"
    assert failed_step2["errors"]["base"] == "cannot_connect"
