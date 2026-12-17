"""Compatibility sensor: sensor.dahua_vto, state OK while connected."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DahuaVTOConfigEntry
from .client import DahuaVTOError
from .entity import DahuaVTOEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: Any,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Legacy YAML platform: no longer supported."""
    _LOGGER.error(
        "YAML configuration of dahua_vto is no longer supported, remove it from "
        "configuration.yaml and add the integration from the UI"
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DahuaVTOConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([DahuaVTOSensor(entry.runtime_data)])


class DahuaVTOSensor(DahuaVTOEntity, SensorEntity):
    """Connection sensor carrying the upstream services."""

    _attr_name = None

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = self._serial

    @property
    def native_value(self) -> str | None:
        """OK while connected."""
        return "OK" if self.coordinator.connected else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Device type and serial, like upstream."""
        info = self.coordinator.system_info
        return {
            "deviceType": info.get("deviceType"),
            "serialNumber": info.get("serialNumber"),
        }

    def _fire_result(self, result: dict, method: Any, tag: Any) -> None:
        result.pop("id", None)
        result.pop("session", None)
        result["method"] = method
        if tag:
            result["tag"] = tag
        self.coordinator.fire_bus_event(result)

    async def async_send_command(
        self, method: Any, params: Any, event: bool, tag: Any, timeout: int
    ) -> None:
        """Send a raw DHIP command."""
        message = dict(method) if isinstance(method, dict) else {"method": method}
        if params:
            message["params"] = params
        result = await self.coordinator.async_call(
            lambda client: client.async_command(message, timeout)
        )
        if event:
            self._fire_result(result, method, tag)

    async def async_send_instance_command(
        self,
        method: Any,
        instance_params: Any,
        params: Any,
        event: bool,
        tag: Any,
        timeout: int,
    ) -> None:
        """Send a DHIP command on a temporary object instance."""
        result = await self.coordinator.async_call(
            lambda client: client.async_instance_command(
                method, instance_params, params, timeout
            )
        )
        if event and result is not None:
            self._fire_result(result, method, tag)

    async def async_open_door(
        self, channel: int, short_number: str, timeout: int
    ) -> None:
        """Open a door."""
        await self.coordinator.async_open_door(channel, short_number, timeout)
