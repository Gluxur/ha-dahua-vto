"""DHIP protocol client for Dahua VTO door stations.

Pure asyncio, no Home Assistant imports. Derived from DahuaVTO by myhomeiot
(https://github.com/myhomeiot/DahuaVTO), GPL-3.0.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import hashlib
import json
import logging
import struct
from typing import Any

_LOGGER = logging.getLogger(__name__)

DAHUA_PROTO_DHIP = 0x5049484400000020
DAHUA_HEADER_FORMAT = "<QLLQQ"
DAHUA_HEADER_LEN = struct.calcsize(DAHUA_HEADER_FORMAT)
DAHUA_REALM_DHIP = 268632079  # Login challenge
DAHUA_LOGIN_PARAMS = {"clientType": "", "ipAddr": "(null)", "loginType": "Direct"}
DEFAULT_KEEPALIVE_INTERVAL = 60
DEFAULT_COMMAND_TIMEOUT = 5


class DahuaVTOError(Exception):
    """Base error."""


class DahuaAuthError(DahuaVTOError):
    """Login rejected."""


class DahuaConnectionError(DahuaVTOError):
    """Not connected, connection failed or lost."""


def _hash_password(username: str, password: str, random: str, realm: str) -> str:
    inner = hashlib.md5(f"{username}:{realm}:{password}".encode()).hexdigest().upper()
    return hashlib.md5(f"{username}:{random}:{inner}".encode()).hexdigest().upper()


class _DHIPProtocol(asyncio.Protocol):
    """Framing layer: bytes in, decoded messages out."""

    def __init__(self, client: DahuaVTOClient) -> None:
        self._client = client
        self._buffer = b""
        self.transport: asyncio.Transport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def connection_lost(self, exc: Exception | None) -> None:
        self._client._on_connection_lost(exc)

    def data_received(self, data: bytes) -> None:
        self._buffer += data
        while len(self._buffer) >= DAHUA_HEADER_LEN:
            proto, *_, length = struct.unpack_from(DAHUA_HEADER_FORMAT, self._buffer)
            if proto != DAHUA_PROTO_DHIP:
                _LOGGER.error("Unexpected protocol header 0x%x, closing", proto)
                self._buffer = b""
                if self.transport is not None:
                    self.transport.close()
                return
            end = DAHUA_HEADER_LEN + length
            if len(self._buffer) < end:
                return
            payload = self._buffer[DAHUA_HEADER_LEN:end].decode("utf-8", "ignore")
            self._buffer = self._buffer[end:]
            _LOGGER.debug("<<< %s", payload.rstrip())
            try:
                message = json.loads(payload)
            except ValueError:
                _LOGGER.warning("Ignoring invalid JSON packet: %s", payload[:200])
                continue
            if isinstance(message, dict):
                self._client._on_message(message)


class DahuaVTOClient:
    """One DHIP session with a VTO."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        *,
        on_event: Callable[[dict], None],
        config_manager_attach: bool = True,
        connect_timeout: float = 10,
        keepalive_timeout: float = DEFAULT_COMMAND_TIMEOUT,
    ) -> None:
        self.host = host
        self.port = port
        self._username = username
        self._password = password
        self._on_event = on_event
        self._config_manager_attach = config_manager_attach
        self._connect_timeout = connect_timeout
        self._keepalive_timeout = keepalive_timeout

        self.system_info: dict | None = None
        self._protocol: _DHIPProtocol | None = None
        self._request_id = 0
        self._session = 0
        self._pending: dict[int, asyncio.Future[dict]] = {}
        self._keepalive_task: asyncio.Task | None = None
        self._closed: asyncio.Future[None] | None = None

    @property
    def connected(self) -> bool:
        """True while the TCP session is open."""
        return (
            self._protocol is not None
            and self._protocol.transport is not None
            and not self._protocol.transport.is_closing()
        )

    async def async_connect(self) -> dict:
        """Connect, log in, attach to events. Return system info."""
        loop = asyncio.get_running_loop()
        self._closed = loop.create_future()
        self._request_id = 0
        self._session = 0
        try:
            async with asyncio.timeout(self._connect_timeout):
                _, self._protocol = await loop.create_connection(
                    lambda: _DHIPProtocol(self), self.host, self.port
                )
        except (OSError, TimeoutError) as err:
            self._protocol = None
            self._closed.set_result(None)
            raise DahuaConnectionError(
                f"Cannot connect to {self.host}:{self.port}: {err}"
            ) from err

        try:
            async with asyncio.timeout(self._connect_timeout):
                keepalive = await self._async_login()
                self._keepalive_task = loop.create_task(
                    self._async_keepalive(keepalive)
                )
                self._send({"method": "eventManager.attach", "params": {"codes": ["All"]}})
                if self._config_manager_attach:
                    self._send(
                        {"method": "configManager.attach", "params": {"name": "CommGlobal"}}
                    )
                reply = await self.async_command({"method": "magicBox.getSystemInfo"})
        except DahuaVTOError:
            await self.async_close()
            raise
        except TimeoutError as err:
            await self.async_close()
            raise DahuaConnectionError("Timeout during login") from err
        except asyncio.CancelledError:
            # Never leave a half-open session (and its keepalive) behind.
            await asyncio.shield(self.async_close())
            raise
        except Exception as err:
            await self.async_close()
            raise DahuaConnectionError(f"Unexpected login error: {err!r}") from err

        params = reply.get("params") or {}
        self.system_info = {
            "deviceType": params.get("deviceType"),
            "serialNumber": params.get("serialNumber"),
        }
        return self.system_info

    async def _async_login(self) -> int:
        """Two-step login. Return the keepalive interval."""
        reply = await self.async_command(
            {"method": "global.login", "params": dict(DAHUA_LOGIN_PARAMS)}
        )
        error = reply.get("error") or {}
        if error.get("code") != DAHUA_REALM_DHIP:
            raise DahuaConnectionError(f"Unexpected login reply: {reply}")
        self._session = reply.get("session", 0)
        challenge = reply.get("params") or {}
        login = dict(DAHUA_LOGIN_PARAMS)
        login["userName"] = self._username
        login["password"] = _hash_password(
            self._username,
            self._password,
            challenge.get("random", ""),
            challenge.get("realm", ""),
        )
        reply = await self.async_command({"method": "global.login", "params": login})
        if reply.get("error") is not None or not reply.get("result"):
            error = reply.get("error") or {}
            raise DahuaAuthError(f"{error.get('code')}: {error.get('message')}")
        params = reply.get("params") or {}
        interval = params.get("keepAliveInterval")
        if not interval:
            _LOGGER.debug("Using default keepAliveInterval")
            interval = DEFAULT_KEEPALIVE_INTERVAL
        return int(interval)

    async def _async_keepalive(self, interval: int) -> None:
        try:
            while True:
                await asyncio.sleep(interval)
                await self.async_command(
                    {
                        "method": "global.keepAlive",
                        "params": {"timeout": interval, "action": True},
                    },
                    timeout=self._keepalive_timeout,
                )
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Keepalive failed (%s), closing", err)
            if self._protocol is not None and self._protocol.transport is not None:
                self._protocol.transport.close()

    def _send(self, message: dict) -> int:
        if not self.connected:
            raise DahuaConnectionError("Not connected")
        self._request_id += 1
        message["id"] = self._request_id
        message["session"] = self._session
        data = json.dumps(message, separators=(",", ":"))
        _LOGGER.debug(">>> %s", data)
        encoded = data.encode("utf-8", "ignore")
        self._protocol.transport.write(  # type: ignore[union-attr]
            struct.pack(
                DAHUA_HEADER_FORMAT,
                DAHUA_PROTO_DHIP,
                self._session,
                self._request_id,
                len(encoded),
                len(encoded),
            )
            + encoded
        )
        return self._request_id

    async def async_command(
        self, message: dict, timeout: float = DEFAULT_COMMAND_TIMEOUT
    ) -> dict:
        """Send a request and wait for its reply (matched by id)."""
        future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        request_id = self._send(message)
        self._pending[request_id] = future
        try:
            async with asyncio.timeout(timeout):
                return await future
        finally:
            self._pending.pop(request_id, None)

    async def async_instance_command(
        self,
        method: str,
        instance_params: Any,
        params: Any,
        timeout: float = DEFAULT_COMMAND_TIMEOUT,
    ) -> dict | None:
        """Create an object instance, call a method on it, destroy it."""
        service = method.partition(".")[0]
        factory = await self.async_command(
            {"method": f"{service}.factory.instance", "params": instance_params},
            timeout,
        )
        object_id = factory.get("result")
        if not object_id:
            return None
        try:
            return await self.async_command(
                {"method": method, "object": object_id, "params": params}, timeout
            )
        finally:
            with contextlib.suppress(DahuaVTOError, TimeoutError):
                await self.async_command(
                    {"method": f"{service}.destroy", "object": object_id}, timeout
                )

    async def async_wait_closed(self) -> None:
        """Wait until the connection is gone."""
        if self._closed is not None:
            await asyncio.shield(self._closed)

    async def async_close(self) -> None:
        """Close the connection (idempotent)."""
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._keepalive_task
            self._keepalive_task = None
        if self._protocol is not None and self._protocol.transport is not None:
            self._protocol.transport.close()
        if self._closed is not None and not self._closed.done():
            await asyncio.shield(self._closed)

    def _on_message(self, message: dict) -> None:
        method = message.get("method")
        if method is None:
            future = self._pending.get(message.get("id"))  # type: ignore[arg-type]
            if future is not None and not future.done():
                future.set_result(message)
            return
        params = message.get("params") or {}
        if method == "client.notifyEventStream":
            for event in params.get("eventList") or []:
                self._emit(event)
        elif method == "client.notifyConfigChange":
            table = params.get("table")
            if isinstance(table, dict):
                table["Code"] = method
                self._emit(table)

    def _emit(self, event: Any) -> None:
        try:
            self._on_event(event)
        except Exception:
            _LOGGER.exception("Error handling VTO event %s", event)

    def _on_connection_lost(self, exc: Exception | None) -> None:
        _LOGGER.debug("Connection to %s lost: %s", self.host, exc)
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            self._keepalive_task = None
        for future in self._pending.values():
            if not future.done():
                future.set_exception(DahuaConnectionError("Connection lost"))
        self._pending.clear()
        if self._closed is not None and not self._closed.done():
            self._closed.set_result(None)
