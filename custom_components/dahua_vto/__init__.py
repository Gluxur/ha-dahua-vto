"""Dahua VTO integration (DHIP, local push)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EVENT, CONF_TIMEOUT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, SERVICE_DEFAULT_TIMEOUT
from .coordinator import DahuaVTOCoordinator

type DahuaVTOConfigEntry = ConfigEntry[DahuaVTOCoordinator]

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.EVENT, Platform.BUTTON]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CONF_CHANNEL = "channel"
CONF_SHORT_NUMBER = "short_number"
CONF_METHOD = "method"
CONF_INSTANCE_PARAMS = "instance_params"
CONF_PARAMS = "params"
CONF_TAG = "tag"

SERVICE_SEND_COMMAND = "send_command"
SERVICE_SEND_INSTANCE_COMMAND = "send_instance_command"
SERVICE_OPEN_DOOR = "open_door"

_COMMON: dict[Any, Any] = {
    vol.Optional(CONF_EVENT, default=True): cv.boolean,
    vol.Optional(CONF_TAG, default=None): object,
    vol.Optional(CONF_TIMEOUT, default=SERVICE_DEFAULT_TIMEOUT): vol.Coerce(int),
}

SEND_COMMAND_SCHEMA = {
    vol.Required(CONF_METHOD): object,
    vol.Optional(CONF_PARAMS, default=None): object,
    **_COMMON,
}
SEND_INSTANCE_COMMAND_SCHEMA = {
    vol.Required(CONF_METHOD): object,
    vol.Optional(CONF_INSTANCE_PARAMS, default=None): object,
    vol.Optional(CONF_PARAMS, default=None): object,
    **_COMMON,
}
OPEN_DOOR_SCHEMA = {
    vol.Required(CONF_CHANNEL): vol.Coerce(int),
    vol.Optional(CONF_SHORT_NUMBER, default="HA"): cv.string,
    vol.Optional(CONF_TIMEOUT, default=SERVICE_DEFAULT_TIMEOUT): vol.Coerce(int),
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services (upstream-compatible names and fields)."""
    for name, schema, func in (
        (SERVICE_SEND_COMMAND, SEND_COMMAND_SCHEMA, "async_send_command"),
        (
            SERVICE_SEND_INSTANCE_COMMAND,
            SEND_INSTANCE_COMMAND_SCHEMA,
            "async_send_instance_command",
        ),
        (SERVICE_OPEN_DOOR, OPEN_DOOR_SCHEMA, "async_open_door"),
    ):
        service.async_register_platform_entity_service(
            hass,
            DOMAIN,
            name,
            entity_domain=SENSOR_DOMAIN,
            schema=schema,
            func=func,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DahuaVTOConfigEntry) -> bool:
    """Connect to the VTO and set up entities."""
    coordinator = DahuaVTOCoordinator(hass, entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DahuaVTOConfigEntry) -> bool:
    """Unload entities; the connection is closed by the on_unload callback."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
