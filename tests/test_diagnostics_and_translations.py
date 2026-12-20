"""Tests for redacted diagnostics, localization parity, services YAML, and code hygiene."""

from __future__ import annotations

import json
from pathlib import Path
import re

import yaml

from homeassistant.components.diagnostics import REDACTED
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.aosmith_ailink.const import (
    CONF_ACCESS_TOKEN,
    CONF_BASE_URL,
    CONF_DEVICE_ID,
    CONF_FAMILY_ID,
    CONF_MOBILE,
    CONF_USER_ID,
    DEFAULT_BASE_URL,
    DOMAIN,
)
from custom_components.aosmith_ailink.coordinator import AOSmithCoordinator
from custom_components.aosmith_ailink.diagnostics import async_get_config_entry_diagnostics
from custom_components.aosmith_ailink.models import AOSmithDevice

COMPONENT_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "aosmith_ailink"


class DummyClient:
    async def async_get_devices(self):
        return []

    async def async_get_realtime(self, device_id: str):
        return {}


async def test_diagnostics_redacts_all_sensitive_fields() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="entry-diag",
        title="Kitchen Boiler",
        data={
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_ACCESS_TOKEN: "SECRET_TOKEN_XYZ",
            CONF_MOBILE: "13800138000",
            CONF_USER_ID: "USER_ID_999",
            CONF_FAMILY_ID: "FAMILY_ID_888",
            CONF_DEVICE_ID: "DEVICE_ID_777",
        },
        options={"scan_interval": 60},
    )
    coordinator = AOSmithCoordinator(hass, DummyClient(), 60)
    coordinator.data = {
        "DEVICE_ID_777": AOSmithDevice(
            device_id="DEVICE_ID_777",
            name="Kitchen Boiler",
            model="LL1GBQ24-E10",
            online=True,
            raw={
                "deviceId": "DEVICE_ID_777",
                "familyId": "FAMILY_ID_888",
                "userId": "USER_ID_999",
                "currUserMobile": "13800138000",
                "sn": "SN_SECRET_12345",
                "waterTEMP": "45",
                "statusInfo": json.dumps(
                    {
                        "profile": {"deviceId": "DEVICE_ID_777", "deviceType": "LL1GBQ24-E10"},
                        "events": [{"outputData": {"waterTEMP": "45"}}],
                    }
                ),
            },
        )
    }
    coordinator.last_raw_realtime["DEVICE_ID_777"] = {
        "code": 0,
        "data": {"deviceId": "DEVICE_ID_777", "waterFlow": "5.0"},
    }
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    diag = await async_get_config_entry_diagnostics(hass, entry)
    serialized = json.dumps(diag, ensure_ascii=False)

    for secret in (
        "SECRET_TOKEN_XYZ",
        "13800138000",
        "USER_ID_999",
        "FAMILY_ID_888",
        "DEVICE_ID_777",
        "SN_SECRET_12345",
    ):
        assert secret not in serialized

    assert diag["entry"]["data"][CONF_ACCESS_TOKEN] == REDACTED
    assert diag["devices"][0]["device_id"] == REDACTED
    assert diag["devices"][0]["raw"]["waterTEMP"] == "45"
    assert diag["devices"][0]["raw"]["statusInfo"]["profile"]["deviceId"] == REDACTED
    assert diag["devices"][0]["realtime"]["data"]["waterFlow"] == "5.0"


def test_translations_and_manifest_and_services_yaml() -> None:
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "0.3.0"
    assert manifest["domain"] == DOMAIN

    strings = json.loads((COMPONENT_DIR / "strings.json").read_text(encoding="utf-8"))
    en_json = json.loads(
        (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    zh_hans = json.loads(
        (COMPONENT_DIR / "translations" / "zh-Hans.json").read_text(encoding="utf-8")
    )
    assert en_json == strings

    def _collect_keys(obj, prefix=""):
        keys = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                path = f"{prefix}.{k}" if prefix else k
                keys.add(path)
                keys |= _collect_keys(v, path)
        return keys

    assert _collect_keys(strings) == _collect_keys(zh_hans)
    assert "switch" not in strings["entity"]
    assert "hot_water" not in strings["entity"]["climate"]
    assert "domestic_hot_water" in strings["entity"]["water_heater"]
    assert "quick_wash_mode" in strings["entity"]["select"]
    assert {"co_alarm", "burner_flame", "fault"} == set(strings["entity"]["binary_sensor"])

    services = yaml.safe_load((COMPONENT_DIR / "services.yaml").read_text(encoding="utf-8"))
    assert services["invoke_method"]["fields"]["device_id"]["required"] is False
    assert "stop_quick_wash" in services
    assert "set_quick_wash_mode" in services
    quick_wash_options = services["set_quick_wash_mode"]["fields"]["mode"]["selector"]["select"][
        "options"
    ]
    assert quick_wash_options == ["off", "one_key", "24h"]
    assert all(isinstance(opt, str) for opt in quick_wash_options)


def test_no_hardcoded_chinese_entity_names_or_duplicate_helpers() -> None:
    assert not (COMPONENT_DIR / "switch.py").exists()

    cjk_pattern = re.compile(r"[\u4e00-\u9fff]")
    for py_file in COMPONENT_DIR.glob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        # Only api.py is allowed Chinese cloud error keywords in AUTH_ERROR_KEYWORDS.
        if py_file.name != "api.py":
            assert not cjk_pattern.search(content), f"Unexpected CJK text in {py_file.name}"
        if py_file.name != "models.py":
            for duplicate in (
                "def _lookup(",
                "def _as_float(",
                "def _coerce_optional_bool(",
                "def _product_type(",
                "def _device_type(",
                "HEATING_STATE_KEYS =",
            ):
                assert duplicate not in content, f"Duplicate helper {duplicate} in {py_file.name}"
