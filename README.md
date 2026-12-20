# A. O. Smith China AILink for Home Assistant

Home Assistant custom integration for A. O. Smith China wall-hung boilers via the AI-Link cloud (`AOSmartHome` / `ailink-api.hotwater.com.cn`).

## What's New in v0.3.0 (Clean Refactor)

- **Native Boiler Entity Matrix (Scheme B)**:
  - `water_heater` (`domestic_hot_water`): native domestic hot-water control with target temperature (35–60°C or device bounds) and zero-cold-water operation modes (`off` / `one_key` / `24h`).
  - `climate` (`space_heating`): dedicated space-heating thermostat supporting `HVACMode.OFF` / `HVACMode.HEAT`, explicit `TURN_ON` / `TURN_OFF` features, and burner-linked `hvac_action` (`OFF` / `HEATING` / `IDLE`).
  - `select` (`quick_wash_mode`): unified zero-cold-water / quick-wash selector (`off` / `one_key` / `24h`) replacing the two mutually-exclusive switches.
  - `binary_sensor`: CO over-standard alarm (`CO`), burner flame status (`HEAT`), and diagnostic fault alert (`PROBLEM`).
  - `sensor`: 10 normalized, strongly typed sensors including heating water pressure (bar), CO concentration/status, heating outlet/return/target temperatures, domestic hot-water current/target temperatures, flow rate (`L/min`), cumulative burning time (`d`), and diagnostic fault code.
  - **Automatic cleanup of retired v0.2.x entities**: on upgrade, legacy `climate.*_hot_water` and redundant `switch.*` (`heating_mode`, `one_key_quick_wash`, `quick_wash_24h`) entity registry entries are removed automatically.
- **Two-Step Auto-Discovery Setup, Reauth & Reconfigure**:
  - Step 1 validates Access Token (recommended) or mobile + password and automatically discovers `user_id`, `family_id`, `mobile`, and available devices.
  - Step 2 lets you select the discovered boiler from a dropdown or manually complete/override identifiers.
  - Supports Home Assistant native **Reauthentication** (`reauth`) when tokens expire and **Reconfigure** (`reconfigure`), plus a fixed Options Flow that preserves existing tokens when left blank.
- **Core Stability Fixes**:
  - Eliminated blank-option token wipe and deprecated `OptionsFlow.config_entry` assignment.
  - Persisted refreshed tokens back to `ConfigEntry` after automatic re-login.
  - Merged all `statusInfo.events[*]` blocks instead of only `events[0]`, and removed generic `status` from online detection.
  - Targeted optimistic cache updates (only real device keys), normalized numeric/boolean unlock (`"45" == 45.0`), debounced delayed cloud verification refresh, and exponential backoff on unsupported `startRealTimeData` endpoints.
  - Full `translation_key` bilingual localization (`en` / `zh-Hans`) and real device `available` state tracking.
- **One-Click Sanitized Diagnostics**:
  - Download full flattened `raw` and `realtime` payloads from Home Assistant's **Download diagnostics** button with automatic redaction of tokens, passwords, phone numbers, `userId`, `familyId`, `deviceId`, and serial numbers.

> **Upgrading from v0.2.x**: Because v0.3.0 adopts the clean Home Assistant entity model, retired `climate.*_hot_water` and `switch.*` entities are automatically removed. Please re-bind any existing dashboard cards or automations to `water_heater.*_domestic_hot_water`, `select.*_quick_wash_mode`, and `climate.*_space_heating`.

## Installation

### Via HACS (Recommended)

1. Add `https://github.com/gx19970920/aosmith-ailink-HA` as a custom repository (Category: Integration) in HACS.
2. Install **A. O. Smith AILink** and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and search for **A. O. Smith AILink**.

### Manual Installation

Copy `custom_components/aosmith_ailink` into your Home Assistant `config/custom_components/` directory, restart Home Assistant, then add **A. O. Smith AILink** from **Settings > Devices & services**.

## Configuration

1. **Step 1 (Credentials)**: Enter your **Access Token** (recommended) or login **Mobile + Password**. The integration validates your credentials and automatically discovers your family and devices.
2. **Step 2 (Device)**: Pick your wall-hung boiler from the discovered list (or enter `device_id` manually if discovery returned empty) and confirm `mobile`, `user_id`, and `family_id` required by `/device/invokeMethod`.
3. **Options / Reconfigure / Reauth**:
   - Use **Configure** (Options) to adjust polling interval, SSL verification, or rotate your Access Token (leaving the token field blank keeps the existing token).
   - Use **Reconfigure** to edit connection URL, credentials, or identifiers.
   - If a token expires and cannot be refreshed automatically, Home Assistant will prompt you to **Reauthenticate**.

## Entities

| Platform | Entity Key | Description |
| --- | --- | --- |
| `water_heater` | `domestic_hot_water` | Domestic hot-water temperature & quick-wash operation mode (`off` / `one_key` / `24h`) |
| `climate` | `space_heating` | Space heating mode (`OFF` / `HEAT`), target temp, and burner `hvac_action` (`OFF` / `HEATING` / `IDLE`) |
| `select` | `quick_wash_mode` | Zero-cold-water / quick-wash cruise mode (`off` / `one_key` / `24h`) |
| `binary_sensor` | `co_alarm` | CO over-standard alarm |
| `binary_sensor` | `burner_flame` | Boiler burner flame active state |
| `binary_sensor` | `fault` | Diagnostic fault indicator |
| `sensor` | `heating_water_pressure` | Heating water pressure (`bar`) |
| `sensor` | `co_concentration` | CO status (`normal` / `abnormal`) or numeric concentration |
| `sensor` | `heating_outlet_temperature` | Heating outlet water temperature (`°C`) |
| `sensor` | `heating_return_temperature` | Heating return water temperature (`°C`) |
| `sensor` | `heating_target_temperature` | Heating target water temperature (`°C`) |
| `sensor` | `domestic_hot_water_current_temperature` | Domestic hot-water current temperature (`°C`) |
| `sensor` | `domestic_hot_water_target_temperature` | Domestic hot-water target temperature (`°C`) |
| `sensor` | `domestic_hot_water_flow_rate` | Domestic hot-water flow rate (`L/min`) |
| `sensor` | `cumulative_burning_time` | Cumulative burning time (`d`) |
| `sensor` | `fault_code` | Diagnostic fault code |

## Services

All services treat `device_id` as optional when a single device is configured.

- `aosmith_ailink.set_heating`: turn space heating on/off (`enabled: true | false`).
- `aosmith_ailink.set_quick_wash_mode`: set zero-cold-water mode (`mode: off | one_key | 24h`).
- `aosmith_ailink.start_one_key_quick_wash`: start one-key quick wash (`SetCruiseOnOff = 1`).
- `aosmith_ailink.start_24h_quick_wash`: start 24-hour quick wash (`SetCruiseOnOff = 2`).
- `aosmith_ailink.stop_quick_wash`: stop quick wash (`SetCruiseOnOff = 0`).
- `aosmith_ailink.invoke_method`: send a raw `/device/invokeMethod` payload for advanced debugging.

```yaml
service: aosmith_ailink.set_quick_wash_mode
data:
  mode: one_key
```

## Diagnostics & Privacy

Use **Settings > Devices & services > A. O. Smith AILink > ⋮ > Download diagnostics** to export a redacted JSON snapshot of your boiler's `raw` and `realtime` payloads for troubleshooting or discovering additional model-specific fields. Access tokens, passwords, phone numbers, `userId`, `familyId`, `deviceId`, and serial numbers are automatically redacted.

## Cloud Endpoints Reference

- `https://ailink-api.hotwater.com.cn`
- `/AiLinkService/user/login`
- `/AiLinkService/family/getFamilyList`
- `/AiLinkService/user/getFamilyIndex`
- `/AiLinkService/appDevice/getDeviceCurrInfo`
- `/AiLinkService/appDevice/getHomepageV2`
- `/AiLinkService/device/getDeviceList`
- `/AiLinkService/device/getUserDeviceList`
- `/AiLinkService/device/invokeMethod`
- `/AiLinkService/tsDevice/startRealTimeData`

## Development & Testing

Run the unit test suite locally with pytest:

```bash
python -m pytest
```

This is an unofficial community integration; cloud API compatibility may vary across boiler models.
