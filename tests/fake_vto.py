"""A fake Dahua VTO speaking enough DHIP for tests."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import hashlib
import json
import struct
from typing import Any

HEADER = "<QLLQQ"
HEADER_LEN = struct.calcsize(HEADER)
PROTO = 0x5049484400000020
REALM_CHALLENGE = 268632079
LOGIN_FAILED = 268632085
SESSION = 1234
RANDOM = "123456789"
REALM = "Login to FAKE123"

Handler = Callable[[dict], dict | None | Awaitable[dict | None]]


def encode(message: dict, session: int = SESSION) -> bytes:
    """Encode one DHIP packet."""
    data = json.dumps(message).encode()
    return (
        struct.pack(HEADER, PROTO, session, message.get("id", 0), len(data), len(data))
        + data
    )


def expected_hash(username: str, password: str) -> str:
    """Password hash a client must send for RANDOM/REALM."""
    inner = hashlib.md5(f"{username}:{REALM}:{password}".encode()).hexdigest().upper()
    return hashlib.md5(f"{username}:{RANDOM}:{inner}".encode()).hexdigest().upper()


class FakeVTO:
    """Minimal DHIP server."""

    def __init__(
        self,
        username: str = "admin",
        password: str = "secret",
        serial: str = "FAKE123",
        device_type: str = "VTO2000A",
    ) -> None:
        self.username = username
        self.password = password
        self.serial = serial
        self.device_type = device_type
        self.keep_alive_interval: int | None = 60
        self.received: list[dict] = []
        self.handlers: dict[str, Handler] = {}
        self.connections = 0
        self.port = 0
        self._server: asyncio.Server | None = None
        self._writers: list[asyncio.StreamWriter] = []
        self._tasks: set[asyncio.Task] = set()

    @property
    def methods(self) -> list[str]:
        """Methods received, in order."""
        return [m.get("method") for m in self.received]

    async def start(self) -> int:
        """Start listening on 127.0.0.1, return the port."""
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        """Stop the server and drop clients."""
        self.drop_connections()
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def drop_connections(self) -> None:
        """Close every client connection."""
        for writer in self._writers:
            writer.close()
        self._writers.clear()

    def send(self, message: dict) -> None:
        """Send a packet to every connected client."""
        self.send_raw(encode(message))

    def send_raw(self, data: bytes) -> None:
        """Send raw bytes to every connected client."""
        for writer in self._writers:
            writer.write(data)

    def push_event(self, event: dict) -> None:
        """Push one event like the VTO event stream does."""
        self.send(
            {
                "method": "client.notifyEventStream",
                "params": {"SID": 513, "eventList": [event]},
                "session": SESSION,
            }
        )

    def push_config_change(self, table: dict) -> None:
        """Push a config change notification."""
        self.send(
            {
                "method": "client.notifyConfigChange",
                "params": {"name": "CommGlobal", "table": table},
                "session": SESSION,
            }
        )

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.connections += 1
        self._writers.append(writer)
        try:
            while True:
                header = await reader.readexactly(HEADER_LEN)
                *_, length = struct.unpack(HEADER, header)
                message = json.loads(await reader.readexactly(length))
                self.received.append(message)
                task = asyncio.get_running_loop().create_task(
                    self._reply(writer, message)
                )
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            if writer in self._writers:
                self._writers.remove(writer)
            writer.close()

    async def _reply(self, writer: asyncio.StreamWriter, message: dict) -> None:
        method = message.get("method")
        handler = self.handlers.get(method)
        if handler is not None:
            reply = handler(message)
            if asyncio.iscoroutine(reply):
                reply = await reply
        else:
            reply = self._default_reply(message)
        if reply is None or writer.is_closing():
            return
        reply.setdefault("id", message["id"])
        reply.setdefault("session", SESSION)
        writer.write(encode(reply))

    def _default_reply(self, message: dict) -> dict[str, Any]:
        method = message.get("method")
        params = message.get("params") or {}
        if method == "global.login":
            if "userName" not in params:
                return {
                    "result": False,
                    "error": {"code": REALM_CHALLENGE, "message": "Component error"},
                    "params": {
                        "random": RANDOM,
                        "realm": REALM,
                        "encryption": "Default",
                    },
                }
            if params["userName"] == self.username and params[
                "password"
            ] == expected_hash(self.username, self.password):
                login_params = (
                    {"keepAliveInterval": self.keep_alive_interval}
                    if self.keep_alive_interval is not None
                    else None
                )
                return {"result": True, "params": login_params}
            return {
                "result": False,
                "error": {"code": LOGIN_FAILED, "message": "Invalid password"},
            }
        if method == "magicBox.getSystemInfo":
            return {
                "result": True,
                "params": {
                    "deviceType": self.device_type,
                    "serialNumber": self.serial,
                },
            }
        if method == "global.keepAlive":
            return {"result": True, "params": {"timeout": params.get("timeout")}}
        if method == "accessControl.factory.instance":
            return {"result": 42}
        return {"result": True, "params": None}
