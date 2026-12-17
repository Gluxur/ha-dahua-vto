"""Connection manager for one Dahua VTO."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .client import DahuaAuthError, DahuaVTOClient, DahuaVTOError
from .const import (
    CONF_CONFIG_MANAGER_ATTACH,
    CONF_RECONNECT_DELAY,
    DEFAULT_RECONNECT_DELAY,
    DOMAIN,
    SIGNAL_CONNECTION,
    SIGNAL_EVENT,
)

_LOGGER = logging.getLogger(__name__)


class DahuaVTOCoordinator:
    """Owns the DHIP client, reconnects, fires events."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.client: DahuaVTOClient | None = None
        self.system_info: dict = {}
        self._loop_task: asyncio.Task | None = None

    @property
    def connected(self) -> bool:
        """True while the VTO session is up."""
        return self.client is not None and self.client.connected

    def _new_client(self) -> DahuaVTOClient:
        data = self.entry.data
        return DahuaVTOClient(
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            on_event=self._on_event,
            config_manager_attach=self.entry.options.get(
                CONF_CONFIG_MANAGER_ATTACH, True
            ),
        )

    async def _async_connect(self) -> None:
        client = self._new_client()
        self.system_info = await client.async_connect()
        self.client = client
        self._signal_connection(True)

    async def async_start(self) -> None:
        """First connection, then keep the session alive in the background."""
        try:
            await self._async_connect()
        except DahuaAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DahuaVTOError as err:
            raise ConfigEntryNotReady(str(err)) from err
        self._loop_task = self.entry.async_create_background_task(
            self.hass, self._async_reconnect_loop(), f"{DOMAIN} reconnect"
        )

    async def async_stop(self) -> None:
        """Stop reconnecting and close the session."""
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
            self._loop_task = None
        if self.client is not None:
            await self.client.async_close()

    async def _async_reconnect_loop(self) -> None:
        delay = self.entry.options.get(CONF_RECONNECT_DELAY, DEFAULT_RECONNECT_DELAY)
        while True:
            if self.client is not None:
                await self.client.async_wait_closed()
                await self.client.async_close()
            self._signal_connection(False)
            warned = False
            while True:
                await asyncio.sleep(delay)
                try:
                    await self._async_connect()
                    break
                except DahuaAuthError as err:
                    _LOGGER.error(
                        "%s: login rejected (%s), reauthentication needed",
                        self.entry.title,
                        err,
                    )
                    self.entry.async_start_reauth(self.hass)
                    return
                except DahuaVTOError as err:
                    log = _LOGGER.debug if warned else _LOGGER.warning
                    log("%s: %s, retry in %s s", self.entry.title, err, delay)
                    warned = True
                except Exception:
                    _LOGGER.exception(
                        "%s: unexpected error, retry in %s s", self.entry.title, delay
                    )
            _LOGGER.info("%s: reconnected", self.entry.title)

    @callback
    def _signal_connection(self, connected: bool) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_CONNECTION.format(self.entry.entry_id), connected
        )

    @property
    def entity_id(self) -> str:
        """Entity id put in bus events (the main sensor)."""
        return (
            er.async_get(self.hass).async_get_entity_id(
                "sensor", DOMAIN, self.entry.unique_id or ""
            )
            or "sensor.dahua_vto"
        )

    @callback
    def fire_bus_event(self, data: dict) -> None:
        """Fire a dahua_vto bus event, upstream-compatible payload."""
        data["entity_id"] = self.entity_id
        self.hass.bus.async_fire(DOMAIN, data)

    @callback
    def _on_event(self, event: dict) -> None:
        if not isinstance(event, dict):
            return
        self.fire_bus_event(event)
        async_dispatcher_send(
            self.hass, SIGNAL_EVENT.format(self.entry.entry_id), event
        )

    async def async_call(self, func: Callable[[DahuaVTOClient], Awaitable[Any]]) -> Any:
        """Run a client call, mapping errors to HomeAssistantError."""
        if not self.connected or self.client is None:
            raise HomeAssistantError("not connected")
        try:
            return await func(self.client)
        except TimeoutError as err:
            raise HomeAssistantError("timeout") from err
        except DahuaVTOError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_open_door(
        self, channel: int, short_number: str = "HA", timeout: float = 5
    ) -> None:
        """Open a door (channel starts at 1)."""
        await self.async_call(
            lambda client: client.async_instance_command(
                "accessControl.openDoor",
                {"channel": channel - 1},
                {"DoorIndex": 0, "ShortNumber": short_number},
                timeout,
            )
        )
