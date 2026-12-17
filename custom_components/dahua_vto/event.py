"""Doorbell event entity."""

from __future__ import annotations

from time import monotonic
from typing import Any

from homeassistant.components.event import (
    EventDeviceClass,
    EventEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DahuaVTOConfigEntry
from .const import RING_DEBOUNCE, SIGNAL_EVENT
from .entity import DahuaVTOEntity

RING_STATES = {1, 2}


def is_ring(event: Any) -> bool:
    """True for a doorbell press: BackKeyLight with State 1 or 2."""
    if not isinstance(event, dict) or event.get("Code") != "BackKeyLight":
        return False
    data = event.get("Data")
    if not isinstance(data, dict):
        return False
    try:
        return int(data.get("State")) in RING_STATES
    except (TypeError, ValueError):
        return False


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DahuaVTOConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the doorbell entity."""
    async_add_entities([DahuaVTODoorbell(entry.runtime_data)])


class DahuaVTODoorbell(DahuaVTOEntity, EventEntity):
    """Fires `ring` when the call button is pressed."""

    _attr_translation_key = "doorbell"
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = ["ring"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._serial}_doorbell"
        self._last_ring: float | None = None

    async def async_added_to_hass(self) -> None:
        """Listen to VTO events."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_EVENT.format(self.coordinator.entry.entry_id),
                self._handle_event,
            )
        )

    @callback
    def _handle_event(self, event: dict) -> None:
        if not is_ring(event):
            return
        now = monotonic()
        if self._last_ring is not None and now - self._last_ring < RING_DEBOUNCE:
            return
        self._last_ring = now
        self._trigger_event("ring")
        self.async_write_ha_state()
