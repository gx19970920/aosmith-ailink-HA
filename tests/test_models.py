"""Unit tests for unified models and payload parsing helpers."""

from __future__ import annotations

from custom_components.aosmith_ailink.models import (
    HEATING_STATE_KEYS,
    as_float,
    build_optimistic_updates,
    clean_str,
    co_alarm,
    co_status,
    coerce_online,
    coerce_optional_bool,
    device_type,
    fault_code,
    find_matched_keys,
    firmware_version,
    has_fault,
    heating_enabled,
    heating_pressure_bar,
    is_burning,
    lookup,
    product_type,
    quick_wash_mode,
    values_match,
)


def test_as_float_sanitizes_invalid_values() -> None:
    assert as_float(45) == 45.0
    assert as_float("45.5") == 45.5
    assert as_float(" 0 ") == 0.0
    assert as_float("") is None
    assert as_float("--") is None
    assert as_float("null") is None
    assert as_float("N/A") is None
    assert as_float(None) is None
    assert as_float(True) is None
    assert as_float(False) is None
    assert as_float("nan") is None
    assert as_float("inf") is None
    assert as_float("abc") is None


def test_lookup_case_insensitive_and_skips_placeholders() -> None:
    raw = {"waterOutTemp": "--", "currTemp": "42", "zeroVal": 0}
    assert lookup(raw, ("waterOutTEMP", "currTemp")) == "42"
    assert lookup(raw, ("zeroval",)) == 0
    assert lookup(raw, ("missing",)) is None


def test_find_matched_keys_and_build_optimistic_updates() -> None:
    raw = {"SHC_On": "0", "waterTEMP": "45"}
    assert find_matched_keys(raw, HEATING_STATE_KEYS, fallback="centralHeating") == ["SHC_On"]
    assert build_optimistic_updates(
        raw, HEATING_STATE_KEYS, "1", fallback="centralHeating"
    ) == {"SHC_On": "1"}

    # Fallback to single canonical key when device payload lacks any candidate key.
    assert build_optimistic_updates(
        {"waterTEMP": "45"}, HEATING_STATE_KEYS, "1", fallback="centralHeating"
    ) == {"centralHeating": "1"}


def test_values_match_normalizes_numbers_and_booleans() -> None:
    assert values_match("45", 45.0) is True
    assert values_match(45, "45.0") is True
    assert values_match("1", True) is True
    assert values_match("0", False) is True
    assert values_match("on", "1") is True
    assert values_match("45", 46.0) is False
    assert values_match(None, "45") is False
    assert values_match(None, None) is True


def test_domain_helpers() -> None:
    assert coerce_optional_bool("1") is True
    assert coerce_optional_bool("0") is False
    assert coerce_optional_bool("unknown") is None

    assert coerce_online("online") is True
    assert coerce_online("0") is False
    assert coerce_online("2") is None

    assert clean_str("  E01 ") == "E01"
    assert clean_str("--") is None

    assert heating_pressure_bar({"pressureValue": "15"}) == 1.5
    assert heating_pressure_bar({"systemPressure": "1.8"}) == 1.8
    assert heating_pressure_bar({"pressureValue": "--"}) is None

    assert co_alarm({"COStatus": "0"}) is False
    assert co_alarm({"COStatus": "1"}) is True
    assert co_status({"COStatus": "0"}) == "normal"
    assert co_status({"COStatus": "1"}) == "abnormal"
    assert co_status({"COValue": "12.5"}) == 12.5
    assert co_status({"COValue": "--"}) is None

    assert is_burning({"fireState": "1"}) is True
    assert is_burning({"fireState": "0"}) is False
    assert is_burning({"flameStatus": "burning"}) is True
    assert is_burning({"flameStatus": "standby"}) is False
    assert is_burning({}) is None

    assert fault_code({"faultCode": "E2"}) == "E2"
    assert has_fault({"faultCode": "E2"}) is True
    assert has_fault({"faultCode": "0"}) is False
    assert has_fault({"faultStatus": "0", "faultCode": "E2"}) is False
    assert has_fault({}) is None

    assert heating_enabled({"centralHeating": "1"}) is True
    assert quick_wash_mode({"preWork": "0"}) == "off"
    assert quick_wash_mode({"preWork": "1"}) == "one_key"
    assert quick_wash_mode({"preWork": "2"}) == "24h"
    assert quick_wash_mode({}) == "off"

    raw_meta = {
        "productMajorClassCode": "24",
        "profile_deviceType": "LL1GBQ24-E10",
        "fwVersion": "1.2.3",
    }
    assert product_type(raw_meta) == "24"
    assert device_type(raw_meta) == "LL1GBQ24-E10"
    assert firmware_version(raw_meta) == "1.2.3"
