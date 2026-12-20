"""Constants for the A. O. Smith AILink integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "aosmith_ailink"

DEFAULT_BASE_URL = "https://ailink-api.hotwater.com.cn"
DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 3600
DEFAULT_TIMEOUT = 20
DEFAULT_OPTIMISTIC_DURATION = 30.0
DEFAULT_COMMAND_REFRESH_DELAY = 4.0

CONF_ACCESS_TOKEN = "access_token"
CONF_BASE_URL = "base_url"
CONF_DEVICE_ID = "device_id"
CONF_FAMILY_ID = "family_id"
CONF_MOBILE = "mobile"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_USER_ID = "user_id"
CONF_VERIFY_SSL = "verify_ssl"

API_PREFIX = "/AiLinkService"

ENDPOINT_LOGIN = f"{API_PREFIX}/user/login"
ENDPOINT_FAMILY_LIST = f"{API_PREFIX}/family/getFamilyList"
ENDPOINT_FAMILY_INDEX = f"{API_PREFIX}/user/getFamilyIndex"
ENDPOINT_DEVICE_CURR_INFO = f"{API_PREFIX}/appDevice/getDeviceCurrInfo"
ENDPOINT_DEVICE_LIST = f"{API_PREFIX}/device/getDeviceList"
ENDPOINT_HOMEPAGE_V2 = f"{API_PREFIX}/appDevice/getHomepageV2"
ENDPOINT_USER_DEVICE_LIST = f"{API_PREFIX}/device/getUserDeviceList"
ENDPOINT_INVOKE = f"{API_PREFIX}/device/invokeMethod"
ENDPOINT_REALTIME = f"{API_PREFIX}/tsDevice/startRealTimeData"

PLATFORMS: list[Platform] = [
    Platform.WATER_HEATER,
    Platform.CLIMATE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

QUICK_WASH_OFF = "off"
QUICK_WASH_ONE_KEY = "one_key"
QUICK_WASH_24H = "24h"
QUICK_WASH_MODES: tuple[str, ...] = (
    QUICK_WASH_OFF,
    QUICK_WASH_ONE_KEY,
    QUICK_WASH_24H,
)
QUICK_WASH_VALUE_TO_MODE: dict[str, str] = {
    "0": QUICK_WASH_OFF,
    "1": QUICK_WASH_ONE_KEY,
    "2": QUICK_WASH_24H,
}
QUICK_WASH_MODE_TO_VALUE: dict[str, str] = {
    QUICK_WASH_OFF: "0",
    QUICK_WASH_ONE_KEY: "1",
    QUICK_WASH_24H: "2",
}

SERVICE_INVOKE_METHOD = "invoke_method"
SERVICE_SET_HEATING = "set_heating"
SERVICE_START_ONE_KEY_QUICK_WASH = "start_one_key_quick_wash"
SERVICE_START_24H_QUICK_WASH = "start_24h_quick_wash"
SERVICE_STOP_QUICK_WASH = "stop_quick_wash"
SERVICE_SET_QUICK_WASH_MODE = "set_quick_wash_mode"

RETIRED_CLIMATE_UNIQUE_ID_SUFFIXES: tuple[str, ...] = ("_hot_water",)
RETIRED_SWITCH_UNIQUE_ID_SUFFIXES: tuple[str, ...] = (
    "_heating_mode",
    "_one_key_quick_wash",
    "_quick_wash_24h",
)
