"""Unified device models and payload parsing helpers for A. O. Smith AILink."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math
from typing import Any

from .const import QUICK_WASH_OFF, QUICK_WASH_VALUE_TO_MODE

INVALID_TEXT_VALUES = frozenset(
    {"", "-", "--", "---", "null", "none", "nan", "n/a", "na", "undefined"}
)

# Canonical and candidate cloud payload keys shared across platforms.
HEATING_STATE_KEYS: tuple[str, ...] = (
    "centralHeating",
    "SHC_On",
    "heatingMode",
    "centralHeatingMode",
    "heatingOnOff",
    "heatOnOff",
    "heatingEnabled",
    "heatEnabled",
    "heatingSwitch",
    "heatSwitch",
    "heatingStatus",
    "heatStatus",
    "heating",
    "isHeatingOn",
    "CHOnOff",
    "chOnOff",
    "warmStatus",
)

DHW_CURRENT_TEMP_KEYS: tuple[str, ...] = (
    "waterOutTEMP",
    "currentTemp",
    "currTemp",
    "roomTemp",
    "temperature",
)

DHW_TARGET_TEMP_KEYS: tuple[str, ...] = (
    "waterTEMP",
    "targetTemp",
    "setTemp",
    "temperatureSet",
    "heatTemp",
)

DHW_MIN_TEMP_KEYS: tuple[str, ...] = ("waterTempSetMin",)
DHW_MAX_TEMP_KEYS: tuple[str, ...] = ("waterTempSetMax",)

HEATING_CURRENT_TEMP_KEYS: tuple[str, ...] = (
    "heatingOutTEMP",
    "heatOutTEMP",
    "chOutTEMP",
    "CHOutTEMP",
    "heatingOutletTEMP",
    "heatingOutletTemp",
    "heatingSupplyTEMP",
    "heatingSupplyTemp",
    "heatingWaterOutTEMP",
    "heatingWaterOutTemp",
    "heatWaterOutTEMP",
    "heatWaterOutTemp",
    "warmOutTEMP",
    "warmOutTemp",
    "outWaterTemp",
    "supplyWaterTemp",
    "heatingCurrentTemp",
    "heatCurrentTemp",
    "roomTemp",
)

HEATING_OUTLET_TEMP_KEYS: tuple[str, ...] = HEATING_CURRENT_TEMP_KEYS[:-3]

HEATING_RETURN_TEMP_KEYS: tuple[str, ...] = (
    "heatingBackTEMP",
    "heatBackTEMP",
    "heatingReturnTEMP",
    "heatingReturnTemp",
    "heatReturnTEMP",
    "heatReturnTemp",
    "chReturnTEMP",
    "CHReturnTEMP",
    "heatingWaterInTEMP",
    "heatingWaterInTemp",
    "heatWaterInTEMP",
    "heatWaterInTemp",
    "warmInTEMP",
    "warmInTemp",
    "returnWaterTemp",
    "backWaterTemp",
)

HEATING_TARGET_TEMP_KEYS: tuple[str, ...] = (
    "heatingTEMP",
    "heatingTemp",
    "heatTEMP",
    "heatTemp",
    "heatingWaterTEMP",
    "heatingWaterTemp",
    "heatWaterTEMP",
    "heatWaterTemp",
    "warmTemp",
    "shcSetTemp",
    "chTEMP",
    "CHTEMP",
    "chTemp",
    "CHTemp",
    "heatingSetTEMP",
    "heatSetTEMP",
    "chSetTEMP",
    "CHSetTEMP",
    "heatingSetTemp",
    "heatSetTemp",
    "heatingTempSet",
    "heatTempSet",
    "heatingTargetTemp",
    "heatTargetTemp",
)

HEATING_MIN_TEMP_KEYS: tuple[str, ...] = (
    "warmTempSetMin",
    "heatingTempSetMin",
    "heatTempSetMin",
    "chTempSetMin",
    "CHTempSetMin",
    "SHC_OutputMinTemp",
)

HEATING_MAX_TEMP_KEYS: tuple[str, ...] = (
    "warmTempSetMax",
    "warmAllowMaxSetTemp",
    "heatingTempSetMax",
    "heatTempSetMax",
    "chTempSetMax",
    "CHTempSetMax",
)

PRESSURE_BAR_KEYS: tuple[str, ...] = (
    "heatingWaterPressure",
    "heatWaterPressure",
    "heatingPressure",
    "heatPressure",
    "systemPressure",
    "sysPressure",
    "waterPressure",
    "pressure",
)

DHW_FLOW_RATE_KEYS: tuple[str, ...] = (
    "waterFlow",
    "waterFlowRate",
    "dhwFlow",
    "dhwFlowRate",
    "domesticHotWaterFlow",
    "domesticHotWaterFlowRate",
    "hotWaterFlow",
    "hotWaterFlowRate",
    "waterOutFlow",
    "flow",
)

BURNING_TIME_KEYS: tuple[str, ...] = (
    "burningTime",
    "burnTime",
    "totalBurningTime",
    "totalBurnTime",
    "accBurningTime",
    "accBurnTime",
    "cumulativeBurningTime",
    "cumulativeBurnTime",
    "deviceFireTime",
    "burningDays",
    "burnDays",
    "useDays",
)

QUICK_WASH_STATE_KEYS: tuple[str, ...] = (
    "preWork",
    "prework",
    "cruiseMode",
    "quickWashMode",
)

BURNING_STATE_KEYS: tuple[str, ...] = (
    "fireState",
    "flameState",
    "flameStatus",
    "burnState",
    "burnStatus",
    "burningStatus",
    "isBurning",
    "fireStatus",
    "fire",
    "flame",
    "combustionState",
    "burnerState",
    "heatingBurnState",
)

CO_STATUS_KEYS: tuple[str, ...] = (
    "COStatus",
    "coStatus",
    "COState",
    "coState",
    "isCOOverStandard",
    "coAlarm",
    "COAlarm",
    "coWarning",
    "COWarning",
)

CO_VALUE_KEYS: tuple[str, ...] = (
    "COValue",
    "coValue",
    "coConcentration",
    "COConcentration",
    "co",
    "CO",
)

FAULT_STATUS_KEYS: tuple[str, ...] = (
    "faultStatus",
    "errorStatus",
    "isFault",
    "hasFault",
    "alarmStatus",
    "malfunctionStatus",
)

FAULT_CODE_KEYS: tuple[str, ...] = (
    "faultCode",
    "errorCode",
    "errCode",
    "alarmCode",
    "malfunctionCode",
    "fault",
    "error",
)

ONLINE_STATE_KEYS: tuple[str, ...] = (
    "online",
    "isOnline",
    "netState",
    "onlineStatus",
    "connectStatus",
    "deviceOnline",
    "netStatus",
)

FIRMWARE_VERSION_KEYS: tuple[str, ...] = (
    "firmwareVersion",
    "fwVersion",
    "softwareVersion",
    "swVersion",
    "mcuVersion",
    "wifiVersion",
    "profile_version",
    "version",
)

SERIAL_NUMBER_KEYS: tuple[str, ...] = (
    "deviceSn",
    "serialNumber",
    "sn",
    "g4Id",
)

PRODUCT_TYPE_KEYS: tuple[str, ...] = (
    "productMajorClassCode",
    "deviceCategory",
    "profile_productType",
    "productType",
)

DEVICE_TYPE_KEYS: tuple[str, ...] = (
    "profile_deviceType",
    "deviceModel",
    "productModel",
    "deviceType",
)


@dataclass(slots=True)
class AOSmithDevice:
    """Normalized device data with the original flattened payload preserved."""

    device_id: str
    name: str
    model: str | None
    online: bool | None
    raw: dict[str, Any]


@dataclass(slots=True)
class AOSmithFamily:
    """Normalized family data discovered from the cloud."""

    family_id: str
    name: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AOSmithDiscoveryResult:
    """Account, family, and device metadata discovered during setup."""

    access_token: str | None = None
    user_id: str | None = None
    mobile: str | None = None
    families: list[AOSmithFamily] = field(default_factory=list)
    devices: list[AOSmithDevice] = field(default_factory=list)


def lookup(
    raw: Mapping[str, Any],
    keys: Sequence[str],
    *,
    skip_empty: bool = True,
) -> Any:
    """Return the first matching non-empty value, case-insensitively."""

    lowered: dict[str, Any] | None = None
    for key in keys:
        found = False
        value: Any = None
        if key in raw:
            found = True
            value = raw[key]
        else:
            if lowered is None:
                lowered = {str(k).lower(): v for k, v in raw.items()}
            lowered_key = key.lower()
            if lowered_key in lowered:
                found = True
                value = lowered[lowered_key]

        if not found or value is None:
            continue
        if skip_empty and isinstance(value, str) and value.strip().lower() in INVALID_TEXT_VALUES:
            continue
        return value
    return None


def find_matched_keys(
    raw: Mapping[str, Any],
    keys: Sequence[str],
    *,
    fallback: str | None = None,
) -> list[str]:
    """Return keys from `keys` that actually exist in `raw`, or a single fallback key."""

    lowered_keys = {str(k).lower(): str(k) for k in raw}
    matched: list[str] = []
    seen: set[str] = set()
    for key in keys:
        actual: str | None = None
        if key in raw:
            actual = key
        elif key.lower() in lowered_keys:
            actual = lowered_keys[key.lower()]
        if actual is not None and actual not in seen:
            matched.append(actual)
            seen.add(actual)

    if matched:
        return matched
    if fallback is not None:
        return [fallback]
    if keys:
        return [keys[0]]
    return []


def build_optimistic_updates(
    raw: Mapping[str, Any],
    keys: Sequence[str],
    value: Any,
    *,
    fallback: str | None = None,
) -> dict[str, Any]:
    """Build a minimal optimistic update dict targeting only real device keys."""

    return {
        key: value
        for key in find_matched_keys(raw, keys, fallback=fallback)
    }


def clean_str(value: Any) -> str | None:
    """Normalize a non-empty string value, filtering common placeholder tokens."""

    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in INVALID_TEXT_VALUES:
        return None
    return text


def as_float(value: Any) -> float | None:
    """Safely coerce a numeric payload value to float, returning None for invalid text."""

    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in INVALID_TEXT_VALUES:
            return None
        try:
            result = float(text)
        except ValueError:
            return None
        return result if math.isfinite(result) else None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def coerce_optional_bool(value: Any) -> bool | None:
    """Coerce common cloud on/off flags to bool."""

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value == 1:
            return True
        if value == 0:
            return False
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "on", "open", "enabled", "enable", "yes", "y"}:
        return True
    if text in {"0", "false", "off", "closed", "disabled", "disable", "no", "n"}:
        return False
    return None


def coerce_online(value: Any) -> bool | None:
    """Coerce common online status flags to bool."""

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value == 1:
            return True
        if value == 0:
            return False
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "online", "on", "yes", "connected"}:
        return True
    if text in {"0", "false", "offline", "off", "no", "disconnected"}:
        return False
    return None


def values_match(cloud_value: Any, optimistic_value: Any) -> bool:
    """Compare cloud and optimistic values with numeric/boolean normalization."""

    if cloud_value is None and optimistic_value is None:
        return True
    if cloud_value is None or optimistic_value is None:
        return False

    if isinstance(cloud_value, bool) or isinstance(optimistic_value, bool):
        cloud_bool = coerce_optional_bool(cloud_value)
        opt_bool = coerce_optional_bool(optimistic_value)
        if cloud_bool is not None and opt_bool is not None:
            return cloud_bool == opt_bool

    cloud_num = as_float(cloud_value)
    opt_num = as_float(optimistic_value)
    if cloud_num is not None and opt_num is not None:
        return math.isclose(cloud_num, opt_num, rel_tol=1e-6, abs_tol=1e-6)

    cloud_bool = coerce_optional_bool(cloud_value)
    opt_bool = coerce_optional_bool(optimistic_value)
    if cloud_bool is not None and opt_bool is not None:
        return cloud_bool == opt_bool

    return str(cloud_value).strip().lower() == str(optimistic_value).strip().lower()


def product_type(raw: Mapping[str, Any]) -> str:
    """Return productType required by invokeMethod.profile."""

    value = clean_str(lookup(raw, PRODUCT_TYPE_KEYS))
    return value or "24"


def device_type(raw: Mapping[str, Any]) -> str | None:
    """Return deviceType required by invokeMethod.profile."""

    return clean_str(lookup(raw, DEVICE_TYPE_KEYS))


def firmware_version(raw: Mapping[str, Any]) -> str | None:
    """Return device firmware version if reported."""

    return clean_str(lookup(raw, FIRMWARE_VERSION_KEYS))


def serial_number(raw: Mapping[str, Any]) -> str | None:
    """Return device serial number if reported."""

    return clean_str(lookup(raw, SERIAL_NUMBER_KEYS))


def heating_enabled(raw: Mapping[str, Any]) -> bool | None:
    """Return whether space heating is turned on."""

    return coerce_optional_bool(lookup(raw, HEATING_STATE_KEYS))


def quick_wash_mode(raw: Mapping[str, Any]) -> str:
    """Return normalized quick-wash mode ('off', 'one_key', '24h')."""

    value = lookup(raw, QUICK_WASH_STATE_KEYS)
    if value is None:
        return QUICK_WASH_OFF
    text = str(value).strip().lower()
    if text in QUICK_WASH_VALUE_TO_MODE:
        return QUICK_WASH_VALUE_TO_MODE[text]
    if text in {"one_key", "24h", "off"}:
        return text
    return QUICK_WASH_OFF


def heating_pressure_bar(raw: Mapping[str, Any]) -> float | None:
    """Return heating water pressure in bar."""

    pressure_value = as_float(lookup(raw, ("pressureValue",)))
    if pressure_value is not None:
        return round(pressure_value / 10, 1)
    return as_float(lookup(raw, PRESSURE_BAR_KEYS))


def is_burning(raw: Mapping[str, Any]) -> bool | None:
    """Return whether the boiler burner flame is currently active."""

    value = lookup(raw, BURNING_STATE_KEYS)
    if value is None:
        return None
    flag = coerce_optional_bool(value)
    if flag is not None:
        return flag
    text = str(value).strip().lower()
    if text in {"burning", "heating", "fire", "firing", "flame", "running", "active"}:
        return True
    if text in {"idle", "standby", "stop", "stopped", "extinguished", "nofire", "no_flame"}:
        return False
    return None


def co_alarm(raw: Mapping[str, Any]) -> bool | None:
    """Return whether CO concentration is reported as over-standard/alarm."""

    value = lookup(raw, CO_STATUS_KEYS)
    if value is None:
        return None
    flag = coerce_optional_bool(value)
    if flag is not None:
        return flag
    text = str(value).strip().lower()
    if text in {"normal", "ok", "safe"}:
        return False
    if text in {"abnormal", "alarm", "warning", "over", "danger", "exceeded"}:
        return True
    return None


def co_status(raw: Mapping[str, Any]) -> str | float | None:
    """Return normalized CO status ('normal'/'abnormal') or numeric CO value."""

    alarm = co_alarm(raw)
    if alarm is False:
        return "normal"
    if alarm is True:
        return "abnormal"
    raw_status = clean_str(lookup(raw, CO_STATUS_KEYS))
    if raw_status is not None:
        return raw_status
    co_value = lookup(raw, CO_VALUE_KEYS)
    numeric = as_float(co_value)
    if numeric is not None:
        return numeric
    return clean_str(co_value)


def fault_code(raw: Mapping[str, Any]) -> str | None:
    """Return diagnostic fault code if present in payload."""

    return clean_str(lookup(raw, FAULT_CODE_KEYS))


def has_fault(raw: Mapping[str, Any]) -> bool | None:
    """Return whether the boiler currently reports a fault."""

    status_flag = coerce_optional_bool(lookup(raw, FAULT_STATUS_KEYS))
    if status_flag is not None:
        return status_flag
    code = fault_code(raw)
    if code is not None:
        return code.lower() not in {"0", "00", "000", "none", "normal", "ok", "no", "false"}
    return None
