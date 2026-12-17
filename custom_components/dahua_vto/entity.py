"""Base entity for Dahua VTO."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DEFAULT_NAME, DOMAIN, SIGNAL_CONNECTION
from .coordinator import DahuaVTOCoordinator


class DahuaVTOEntity(Entity):
    """Entity bound to one VTO, available while connected."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: DahuaVTOCoordinator) -> None:
        self.coordinator = coordinator
        serial = coordinator.entry.unique_id or coordinator.entry.entry_id
        self._serial = serial
        info = coordinator.system_info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            name=DEFAULT_NAME,
            manufacturer="Dahua",
            model=info.get("deviceType"),
            serial_number=info.get("serialNumber"),
        )

    @property
    def available(self) -> bool:
        """Available while the DHIP session is up."""
        return self.coordinator.connected

    async def async_added_to_hass(self) -> None:
        """Follow connection changes."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_CONNECTION.format(self.coordinator.entry.entry_id),
                self._handle_connection,
            )
        )

    @callback
    def _handle_connection(self, connected: bool) -> None:
        self.async_write_ha_state()
