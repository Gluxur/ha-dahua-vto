"""Config flow for Dahua VTO."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback

from .client import DahuaAuthError, DahuaVTOClient, DahuaVTOError
from .const import (
    CONF_CONFIG_MANAGER_ATTACH,
    CONF_RECONNECT_DELAY,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_OPTIONS = {
    CONF_CONFIG_MANAGER_ATTACH: True,
    CONF_RECONNECT_DELAY: DEFAULT_RECONNECT_DELAY,
}


def _connection_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
            vol.Required(
                CONF_USERNAME, default=defaults.get(CONF_USERNAME, "admin")
            ): str,
            vol.Required(CONF_PASSWORD): str,
        }
    )


async def async_validate_input(hass: HomeAssistant, data: Mapping[str, Any]) -> dict:
    """Log in once and return the VTO system info."""
    client = DahuaVTOClient(
        data[CONF_HOST],
        data[CONF_PORT],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        on_event=lambda event: None,
        config_manager_attach=False,
    )
    try:
        return await client.async_connect()
    finally:
        await client.async_close()


async def _async_try(
    hass: HomeAssistant, data: Mapping[str, Any], errors: dict[str, str]
) -> dict | None:
    try:
        return await async_validate_input(hass, data)
    except DahuaAuthError:
        errors["base"] = "invalid_auth"
    except DahuaVTOError:
        errors["base"] = "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error while validating the VTO")
        errors["base"] = "unknown"
    return None


class DahuaVTOConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Dahua VTO."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for connection details."""
        errors: dict[str, str] = {}
        if user_input is not None:
            info = await _async_try(self.hass, user_input, errors)
            if info is not None:
                await self.async_set_unique_id(info.get("serialNumber"))
                self._abort_if_unique_id_configured(
                    updates={
                        CONF_HOST: user_input[CONF_HOST],
                        CONF_PORT: user_input[CONF_PORT],
                    }
                )
                return self.async_create_entry(
                    title=DEFAULT_NAME, data=user_input, options=DEFAULT_OPTIONS
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_connection_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            info = await _async_try(self.hass, data, errors)
            if info is not None:
                await self.async_set_unique_id(info.get("serialNumber"))
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, port or credentials."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            info = await _async_try(self.hass, user_input, errors)
            if info is not None:
                await self.async_set_unique_id(info.get("serialNumber"))
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(user_input or entry.data),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DahuaVTOOptionsFlow:
        """Options flow."""
        return DahuaVTOOptionsFlow()


class DahuaVTOOptionsFlow(OptionsFlowWithReload):
    """Options: config change events, reconnect delay."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = {**DEFAULT_OPTIONS, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CONFIG_MANAGER_ATTACH,
                        default=options[CONF_CONFIG_MANAGER_ATTACH],
                    ): bool,
                    vol.Required(
                        CONF_RECONNECT_DELAY, default=options[CONF_RECONNECT_DELAY]
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                }
            ),
        )
