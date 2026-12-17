"""Open-door button (disabled by default)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DahuaVTOConfigEntry
from .const import SERVICE_DEFAULT_TIMEOUT
from .entity import DahuaVTOEntity

DOOR_CHANNEL = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DahuaVTOConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([DahuaVTOOpenDoorButton(entry.runtime_data)])


class DahuaVTOOpenDoorButton(DahuaVTOEntity, ButtonEntity):
    """Opens door channel 1."""

    _attr_translation_key = "open_door"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._serial}_open_door"

    async def async_press(self) -> None:
        """Open the door."""
        await self.coordinator.async_open_door(
            DOOR_CHANNEL, "HA", SERVICE_DEFAULT_TIMEOUT
        )
