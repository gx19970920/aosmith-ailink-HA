"""Config, options, reauth, and reconfigure flows for A. O. Smith AILink."""

from __future__ import annotations

from typing import Any

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import (
    AOSmithApiError,
    AOSmithAuthError,
    AOSmithClient,
    AOSmithConnectionError,
)
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_BASE_URL,
    CONF_DEVICE_ID,
    CONF_FAMILY_ID,
    CONF_MOBILE,
    CONF_USER_ID,
    CONF_VERIFY_SSL,
    DEFAULT_BASE_URL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .models import AOSmithDevice, AOSmithDiscoveryResult, clean_str, lookup

SCAN_INTERVAL_VALIDATOR = vol.All(
    vol.Coerce(int),
    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
)


def _is_valid_base_url(url: str) -> bool:
    return url.startswith(("http://", "https://")) and len(url) > 8


class AOSmithConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for A. O. Smith AILink."""

    VERSION = 1

    def __init__(self) -> None:
        self._user_config: dict[str, Any] = {}
        self._discovery: AOSmithDiscoveryResult | None = None
        self._reauth_entry: config_entries.ConfigEntry | None = None
        self._reconfigure_entry: config_entries.ConfigEntry | None = None

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Create the options flow (using HA's built-in config_entry property)."""

        return AOSmithOptionsFlow()

    async def _async_validate_and_discover(
        self,
        *,
        base_url: str,
        access_token: str | None,
        username: str | None,
        password: str | None,
        verify_ssl: bool,
        family_id: str | None = None,
        user_id: str | None = None,
        mobile: str | None = None,
        device_id: str | None = None,
    ) -> AOSmithDiscoveryResult:
        """Validate credentials against the cloud and discover account/devices."""

        session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
        client = AOSmithClient(
            session,
            base_url,
            username=username,
            password=password,
            access_token=access_token,
            family_id=family_id,
            user_id=user_id,
            mobile=mobile,
            device_id=device_id,
            timeout=DEFAULT_TIMEOUT,
            verify_ssl=verify_ssl,
        )
        return await client.async_discover_account()

    async def _async_validate_manual_device(
        self,
        *,
        base_url: str,
        access_token: str | None,
        username: str | None,
        password: str | None,
        verify_ssl: bool,
        device_id: str,
        family_id: str | None = None,
        user_id: str | None = None,
        mobile: str | None = None,
    ) -> list[AOSmithDevice]:
        """Validate connectivity using manually supplied device_id / family_id."""

        session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
        client = AOSmithClient(
            session,
            base_url,
            username=username,
            password=password,
            access_token=access_token,
            family_id=family_id,
            user_id=user_id,
            mobile=mobile,
            device_id=device_id,
            timeout=DEFAULT_TIMEOUT,
            verify_ssl=verify_ssl,
        )
        return await client.async_get_devices(family_id=family_id, filter_configured=True)

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Step 1: Collect credentials, validate with cloud, and discover devices."""

        errors: dict[str, str] = {}
        if user_input is not None:
            base_url = str(user_input.get(CONF_BASE_URL, DEFAULT_BASE_URL)).strip().rstrip("/")
            access_token = clean_str(user_input.get(CONF_ACCESS_TOKEN))
            username = clean_str(user_input.get(CONF_USERNAME))
            password = user_input.get(CONF_PASSWORD) or None
            verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, True))

            if not _is_valid_base_url(base_url):
                errors[CONF_BASE_URL] = "invalid_url"
            elif not access_token and not (username and password):
                errors["base"] = "auth_required"
            else:
                try:
                    discovery = await self._async_validate_and_discover(
                        base_url=base_url,
                        access_token=access_token,
                        username=username,
                        password=password,
                        verify_ssl=verify_ssl,
                    )
                except AOSmithAuthError:
                    errors["base"] = "invalid_auth"
                except AOSmithConnectionError:
                    errors["base"] = "cannot_connect"
                except AOSmithApiError:
                    # Graceful fallback: allow proceeding to Step 2 manual ID input
                    # if parameterless discovery failed with an HTTP 200 business error.
                    self._user_config = {
                        CONF_BASE_URL: base_url,
                        CONF_ACCESS_TOKEN: access_token,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_VERIFY_SSL: verify_ssl,
                    }
                    self._discovery = AOSmithDiscoveryResult(
                        access_token=access_token,
                        mobile=username,
                    )
                    return await self.async_step_device()
                else:
                    self._user_config = {
                        CONF_BASE_URL: base_url,
                        CONF_ACCESS_TOKEN: discovery.access_token or access_token,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_VERIFY_SSL: verify_ssl,
                    }
                    self._discovery = discovery
                    return await self.async_step_device()

        default_url = (user_input or {}).get(CONF_BASE_URL, DEFAULT_BASE_URL)
        default_username = (user_input or {}).get(CONF_USERNAME, "")
        default_verify_ssl = bool((user_input or {}).get(CONF_VERIFY_SSL, True))

        schema = vol.Schema(
            {
                vol.Required(CONF_BASE_URL, default=default_url): str,
                vol.Optional(CONF_ACCESS_TOKEN): str,
                vol.Optional(CONF_USERNAME, default=default_username): str,
                vol.Optional(CONF_PASSWORD): str,
                vol.Optional(CONF_VERIFY_SSL, default=default_verify_ssl): bool,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_device(self, user_input: dict[str, Any] | None = None):
        """Step 2: Select discovered boiler or fill/override identifiers manually."""

        errors: dict[str, str] = {}
        discovery = self._discovery or AOSmithDiscoveryResult()
        device_map = {dev.device_id: dev for dev in discovery.devices}
        device_options = {
            dev.device_id: (
                f"{dev.name} ({dev.model}) [{dev.device_id}]"
                if dev.model and dev.model != dev.name
                else f"{dev.name} [{dev.device_id}]"
            )
            for dev in discovery.devices
        }
        default_family_id = discovery.families[0].family_id if discovery.families else ""
        default_user_id = discovery.user_id or ""
        default_mobile = discovery.mobile or self._user_config.get(CONF_USERNAME) or ""

        if user_input is not None:
            device_id = clean_str(user_input.get(CONF_DEVICE_ID))
            if not device_id:
                errors[CONF_DEVICE_ID] = "device_required"
            else:
                selected_device = device_map.get(device_id)
                device_family_id = (
                    clean_str(lookup(selected_device.raw, ("familyId", "family_id")))
                    if selected_device
                    else None
                )
                family_id = (
                    clean_str(user_input.get(CONF_FAMILY_ID))
                    or device_family_id
                    or clean_str(default_family_id)
                )
                user_id = clean_str(user_input.get(CONF_USER_ID)) or clean_str(default_user_id)
                mobile = clean_str(user_input.get(CONF_MOBILE)) or clean_str(default_mobile)
                scan_interval = int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))

                if selected_device is None:
                    try:
                        validated_devices = await self._async_validate_manual_device(
                            base_url=self._user_config[CONF_BASE_URL],
                            access_token=self._user_config.get(CONF_ACCESS_TOKEN),
                            username=self._user_config.get(CONF_USERNAME),
                            password=self._user_config.get(CONF_PASSWORD),
                            verify_ssl=self._user_config.get(CONF_VERIFY_SSL, True),
                            device_id=device_id,
                            family_id=family_id,
                            user_id=user_id,
                            mobile=mobile,
                        )
                    except AOSmithAuthError:
                        errors["base"] = "invalid_auth"
                    except AOSmithApiError:
                        errors["base"] = "cannot_connect"
                    else:
                        if validated_devices:
                            selected_device = validated_devices[0]

                if not errors:
                    unique_id = f"{DOMAIN}_{device_id}"
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()

                    entry_data: dict[str, Any] = {
                        CONF_BASE_URL: self._user_config[CONF_BASE_URL],
                        CONF_DEVICE_ID: device_id,
                        CONF_SCAN_INTERVAL: scan_interval,
                        CONF_VERIFY_SSL: self._user_config.get(CONF_VERIFY_SSL, True),
                    }
                    if self._user_config.get(CONF_ACCESS_TOKEN):
                        entry_data[CONF_ACCESS_TOKEN] = self._user_config[CONF_ACCESS_TOKEN]
                    if self._user_config.get(CONF_USERNAME) or mobile:
                        entry_data[CONF_USERNAME] = self._user_config.get(CONF_USERNAME) or mobile
                    if self._user_config.get(CONF_PASSWORD):
                        entry_data[CONF_PASSWORD] = self._user_config[CONF_PASSWORD]
                    if mobile:
                        entry_data[CONF_MOBILE] = mobile
                    if user_id:
                        entry_data[CONF_USER_ID] = user_id
                    if family_id:
                        entry_data[CONF_FAMILY_ID] = family_id

                    title = (
                        selected_device.name
                        if selected_device and selected_device.name
                        else "A. O. Smith AILink"
                    )
                    return self.async_create_entry(title=title, data=entry_data)

        schema_fields: dict[Any, Any] = {}
        if device_options:
            default_device_id = next(iter(device_options))
            schema_fields[vol.Required(CONF_DEVICE_ID, default=default_device_id)] = vol.In(
                device_options
            )
        else:
            schema_fields[vol.Required(CONF_DEVICE_ID)] = str

        schema_fields[vol.Optional(CONF_MOBILE, default=default_mobile)] = str
        schema_fields[vol.Optional(CONF_USER_ID, default=default_user_id)] = str
        schema_fields[vol.Optional(CONF_FAMILY_ID, default=default_family_id)] = str
        schema_fields[vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL)] = (
            SCAN_INTERVAL_VALIDATOR
        )

        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(schema_fields),
            errors=errors,
            description_placeholders={
                "discovered_count": str(len(discovery.devices)),
            },
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        """Handle reauthentication when token/credentials expire."""

        entry_id = self.context.get("entry_id")
        self._reauth_entry = (
            self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        """Prompt user for a fresh token or password login to recover authentication."""

        entry = self._reauth_entry
        if entry is None:
            return self.async_abort(reason="unknown_entry")

        errors: dict[str, str] = {}
        if user_input is not None:
            access_token = clean_str(user_input.get(CONF_ACCESS_TOKEN))
            username = clean_str(user_input.get(CONF_USERNAME)) or clean_str(
                entry.data.get(CONF_USERNAME) or entry.data.get(CONF_MOBILE)
            )
            password = user_input.get(CONF_PASSWORD) or None
            base_url = entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL)
            verify_ssl = bool(
                entry.options.get(CONF_VERIFY_SSL, entry.data.get(CONF_VERIFY_SSL, True))
            )

            if not access_token and not (username and password):
                errors["base"] = "auth_required"
            else:
                try:
                    discovery = await self._async_validate_and_discover(
                        base_url=base_url,
                        access_token=access_token,
                        username=username,
                        password=password,
                        verify_ssl=verify_ssl,
                        family_id=entry.data.get(CONF_FAMILY_ID),
                        user_id=entry.data.get(CONF_USER_ID),
                        mobile=entry.data.get(CONF_MOBILE),
                        device_id=entry.data.get(CONF_DEVICE_ID),
                    )
                except AOSmithAuthError:
                    errors["base"] = "invalid_auth"
                except AOSmithConnectionError:
                    errors["base"] = "cannot_connect"
                except AOSmithApiError:
                    # Graceful fallback: allow proceeding to Step 2 manual ID input
                    # if parameterless discovery failed with an HTTP 200 business error.
                    self._user_config = {
                        CONF_BASE_URL: base_url,
                        CONF_ACCESS_TOKEN: access_token,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_VERIFY_SSL: verify_ssl,
                    }
                    self._discovery = AOSmithDiscoveryResult(
                        access_token=access_token,
                        mobile=username,
                    )
                    return await self.async_step_device()
                else:
                    updated_data = dict(entry.data)
                    new_token = discovery.access_token or access_token
                    if new_token:
                        updated_data[CONF_ACCESS_TOKEN] = new_token
                    if username:
                        updated_data[CONF_USERNAME] = username
                    if password:
                        updated_data[CONF_PASSWORD] = password
                    if discovery.user_id and not updated_data.get(CONF_USER_ID):
                        updated_data[CONF_USER_ID] = discovery.user_id
                    if discovery.mobile and not updated_data.get(CONF_MOBILE):
                        updated_data[CONF_MOBILE] = discovery.mobile

                    updated_options = dict(entry.options)
                    updated_options.pop(CONF_ACCESS_TOKEN, None)

                    self.hass.config_entries.async_update_entry(
                        entry,
                        data=updated_data,
                        options=updated_options,
                    )
                    await self.hass.config_entries.async_reload(entry.entry_id)
                    return self.async_abort(reason="reauth_successful")

        default_username = entry.data.get(CONF_USERNAME) or entry.data.get(CONF_MOBILE) or ""
        schema = vol.Schema(
            {
                vol.Optional(CONF_ACCESS_TOKEN): str,
                vol.Optional(CONF_USERNAME, default=default_username): str,
                vol.Optional(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        """Allow reconfiguring connection, credentials, and device identifiers."""

        entry_id = self.context.get("entry_id")
        entry = self._reconfigure_entry or (
            self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        )
        if entry is None:
            return self.async_abort(reason="unknown_entry")
        self._reconfigure_entry = entry

        current_data = entry.data
        current_options = entry.options
        existing_token = clean_str(current_options.get(CONF_ACCESS_TOKEN)) or clean_str(
            current_data.get(CONF_ACCESS_TOKEN)
        )
        existing_password = current_data.get(CONF_PASSWORD) or None
        errors: dict[str, str] = {}

        if user_input is not None:
            base_url = str(user_input.get(CONF_BASE_URL, DEFAULT_BASE_URL)).strip().rstrip("/")
            access_token = clean_str(user_input.get(CONF_ACCESS_TOKEN)) or existing_token
            username = clean_str(user_input.get(CONF_USERNAME))
            password = user_input.get(CONF_PASSWORD) or existing_password
            mobile = clean_str(user_input.get(CONF_MOBILE))
            user_id = clean_str(user_input.get(CONF_USER_ID))
            family_id = clean_str(user_input.get(CONF_FAMILY_ID))
            device_id = clean_str(user_input.get(CONF_DEVICE_ID))
            scan_interval = int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
            verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, True))

            if not _is_valid_base_url(base_url):
                errors[CONF_BASE_URL] = "invalid_url"
            elif not access_token and not (username and password):
                errors["base"] = "auth_required"
            elif not device_id:
                errors[CONF_DEVICE_ID] = "device_required"
            else:
                try:
                    discovery = await self._async_validate_and_discover(
                        base_url=base_url,
                        access_token=access_token,
                        username=username,
                        password=password,
                        verify_ssl=verify_ssl,
                        family_id=family_id,
                        user_id=user_id,
                        mobile=mobile,
                        device_id=device_id,
                    )
                except AOSmithAuthError:
                    errors["base"] = "invalid_auth"
                except AOSmithConnectionError:
                    errors["base"] = "cannot_connect"
                except AOSmithApiError:
                    # Graceful fallback: allow proceeding to Step 2 manual ID input
                    # if parameterless discovery failed with an HTTP 200 business error.
                    self._user_config = {
                        CONF_BASE_URL: base_url,
                        CONF_ACCESS_TOKEN: access_token,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_VERIFY_SSL: verify_ssl,
                    }
                    self._discovery = AOSmithDiscoveryResult(
                        access_token=access_token,
                        mobile=username,
                    )
                    return await self.async_step_device()
                else:
                    updated_data: dict[str, Any] = {
                        CONF_BASE_URL: base_url,
                        CONF_DEVICE_ID: device_id,
                        CONF_SCAN_INTERVAL: scan_interval,
                        CONF_VERIFY_SSL: verify_ssl,
                    }
                    effective_token = discovery.access_token or access_token
                    if effective_token:
                        updated_data[CONF_ACCESS_TOKEN] = effective_token
                    if username or mobile:
                        updated_data[CONF_USERNAME] = username or mobile
                    if password:
                        updated_data[CONF_PASSWORD] = password
                    if mobile or discovery.mobile:
                        updated_data[CONF_MOBILE] = mobile or discovery.mobile
                    if user_id or discovery.user_id:
                        updated_data[CONF_USER_ID] = user_id or discovery.user_id
                    if family_id:
                        updated_data[CONF_FAMILY_ID] = family_id
                    elif discovery.families:
                        updated_data[CONF_FAMILY_ID] = discovery.families[0].family_id

                    new_unique_id = f"{DOMAIN}_{device_id}"
                    await self.async_set_unique_id(new_unique_id)
                    if new_unique_id != entry.unique_id:
                        self._abort_if_unique_id_configured()

                    updated_options = dict(current_options)
                    updated_options.pop(CONF_ACCESS_TOKEN, None)
                    updated_options[CONF_SCAN_INTERVAL] = scan_interval
                    updated_options[CONF_VERIFY_SSL] = verify_ssl

                    self.hass.config_entries.async_update_entry(
                        entry,
                        unique_id=new_unique_id,
                        data=updated_data,
                        options=updated_options,
                    )
                    await self.hass.config_entries.async_reload(entry.entry_id)
                    return self.async_abort(reason="reconfigure_successful")

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_BASE_URL,
                    default=current_data.get(CONF_BASE_URL, DEFAULT_BASE_URL),
                ): str,
                vol.Optional(CONF_ACCESS_TOKEN, default=""): str,
                vol.Optional(
                    CONF_MOBILE,
                    default=current_data.get(CONF_MOBILE, ""),
                ): str,
                vol.Optional(
                    CONF_USERNAME,
                    default=current_data.get(CONF_USERNAME, ""),
                ): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
                vol.Optional(
                    CONF_USER_ID,
                    default=current_data.get(CONF_USER_ID, ""),
                ): str,
                vol.Optional(
                    CONF_FAMILY_ID,
                    default=current_data.get(CONF_FAMILY_ID, ""),
                ): str,
                vol.Required(
                    CONF_DEVICE_ID,
                    default=current_data.get(CONF_DEVICE_ID, ""),
                ): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=current_options.get(
                        CONF_SCAN_INTERVAL,
                        current_data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ),
                ): SCAN_INTERVAL_VALIDATOR,
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=current_options.get(
                        CONF_VERIFY_SSL,
                        current_data.get(CONF_VERIFY_SSL, True),
                    ),
                ): bool,
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
        )


class AOSmithOptionsFlow(config_entries.OptionsFlow):
    """Handle options for A. O. Smith AILink without overwriting blank tokens."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Manage the options."""

        if user_input is not None:
            new_options = dict(self.config_entry.options)
            new_options[CONF_SCAN_INTERVAL] = int(
                user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            )
            new_options[CONF_VERIFY_SSL] = bool(user_input.get(CONF_VERIFY_SSL, True))

            entered_token = clean_str(user_input.get(CONF_ACCESS_TOKEN))
            if entered_token:
                new_options[CONF_ACCESS_TOKEN] = entered_token
            else:
                # Never overwrite a valid token with an empty string; clean up any stale blank entry.
                existing_opt_token = clean_str(new_options.get(CONF_ACCESS_TOKEN))
                if existing_opt_token:
                    new_options[CONF_ACCESS_TOKEN] = existing_opt_token
                else:
                    new_options.pop(CONF_ACCESS_TOKEN, None)

            return self.async_create_entry(title="", data=new_options)

        current_options = self.config_entry.options
        current_data = self.config_entry.data

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=current_options.get(
                        CONF_SCAN_INTERVAL,
                        current_data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ),
                ): SCAN_INTERVAL_VALIDATOR,
                vol.Optional(CONF_ACCESS_TOKEN, default=""): str,
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=current_options.get(
                        CONF_VERIFY_SSL,
                        current_data.get(CONF_VERIFY_SSL, True),
                    ),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
