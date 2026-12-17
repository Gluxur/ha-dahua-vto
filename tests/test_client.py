"""Tests for the DHIP client."""

import asyncio
import socket
import struct

import pytest

from custom_components.dahua_vto import client as client_mod
from custom_components.dahua_vto.client import (
    DahuaAuthError,
    DahuaConnectionError,
    DahuaVTOClient,
)

from .fake_vto import SESSION, encode, expected_hash


def make_client(vto, events=None, **kwargs) -> DahuaVTOClient:
    collected = events if events is not None else []
    return DahuaVTOClient(
        "127.0.0.1",
        vto.port,
        kwargs.pop("username", vto.username),
        kwargs.pop("password", vto.password),
        on_event=collected.append,
        **kwargs,
    )


async def wait_for(predicate, timeout=2.0):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


async def test_login_and_system_info(fake_vto):
    client = make_client(fake_vto)
    info = await client.async_connect()
    try:
        assert info == {"deviceType": "VTO2000A", "serialNumber": "FAKE123"}
        assert client.system_info == info
        assert client.connected
        assert fake_vto.methods[:2] == ["global.login", "global.login"]
        for method in (
            "eventManager.attach",
            "configManager.attach",
            "magicBox.getSystemInfo",
        ):
            assert method in fake_vto.methods
        second = fake_vto.received[1]
        assert second["params"]["password"] == expected_hash("admin", "secret")
        assert second["session"] == SESSION
    finally:
        await client.async_close()


async def test_login_params_not_mutated(fake_vto):
    client = make_client(fake_vto)
    await client.async_connect()
    await client.async_close()
    assert "userName" not in client_mod.DAHUA_LOGIN_PARAMS
    assert "password" not in client_mod.DAHUA_LOGIN_PARAMS


async def test_wrong_password_raises_auth_error(fake_vto):
    client = make_client(fake_vto, password="other")
    with pytest.raises(DahuaAuthError):
        await client.async_connect()
    assert not client.connected


async def test_connection_refused_raises_connection_error(socket_enabled):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    client = DahuaVTOClient("127.0.0.1", port, "a", "b", on_event=lambda e: None)
    with pytest.raises(DahuaConnectionError):
        await client.async_connect()


async def test_config_manager_attach_disabled(fake_vto):
    client = make_client(fake_vto, config_manager_attach=False)
    await client.async_connect()
    await client.async_close()
    assert "configManager.attach" not in fake_vto.methods
    assert "eventManager.attach" in fake_vto.methods


async def test_events_forwarded(fake_vto):
    events = []
    client = make_client(fake_vto, events)
    await client.async_connect()
    try:
        fake_vto.push_event({"Code": "BackKeyLight", "Data": {"State": 1}})
        fake_vto.push_config_change({"X": 1})
        await wait_for(lambda: len(events) == 2)
        assert events[0] == {"Code": "BackKeyLight", "Data": {"State": 1}}
        assert events[1] == {"X": 1, "Code": "client.notifyConfigChange"}
    finally:
        await client.async_close()


async def test_concurrent_commands(fake_vto):
    async def slow(message):
        await asyncio.sleep(0.2)
        return {"result": True, "params": {"who": "slow"}}

    fake_vto.handlers["test.slow"] = slow
    fake_vto.handlers["test.fast"] = lambda m: {
        "result": True,
        "params": {"who": "fast"},
    }
    client = make_client(fake_vto)
    await client.async_connect()
    try:
        slow_reply, fast_reply = await asyncio.gather(
            client.async_command({"method": "test.slow"}),
            client.async_command({"method": "test.fast"}),
        )
        assert slow_reply["params"] == {"who": "slow"}
        assert fast_reply["params"] == {"who": "fast"}
    finally:
        await client.async_close()


async def test_split_and_coalesced_packets(fake_vto):
    events = []
    client = make_client(fake_vto, events)
    await client.async_connect()
    try:

        def packet(n):
            return encode(
                {
                    "method": "client.notifyEventStream",
                    "params": {"eventList": [{"Code": f"E{n}"}]},
                }
            )

        first = packet(1)
        for chunk in (first[:10], first[10:40], first[40:]):
            fake_vto.send_raw(chunk)
            await asyncio.sleep(0.05)
        fake_vto.send_raw(packet(2) + packet(3))
        await wait_for(lambda: len(events) == 3)
        assert [e["Code"] for e in events] == ["E1", "E2", "E3"]
    finally:
        await client.async_close()


async def test_instance_command_destroys(fake_vto):
    client = make_client(fake_vto)
    await client.async_connect()
    try:
        result = await client.async_instance_command(
            "accessControl.openDoor",
            {"channel": 0},
            {"DoorIndex": 0, "ShortNumber": "HA"},
        )
        assert result["result"] is True
        await wait_for(lambda: "accessControl.destroy" in fake_vto.methods)
        by_method = {m["method"]: m for m in fake_vto.received}
        assert by_method["accessControl.factory.instance"]["params"] == {"channel": 0}
        assert by_method["accessControl.openDoor"]["object"] == 42
        assert by_method["accessControl.openDoor"]["params"] == {
            "DoorIndex": 0,
            "ShortNumber": "HA",
        }
        assert by_method["accessControl.destroy"]["object"] == 42
    finally:
        await client.async_close()


async def test_instance_command_no_object(fake_vto):
    fake_vto.handlers["accessControl.factory.instance"] = lambda m: {"result": 0}
    client = make_client(fake_vto)
    await client.async_connect()
    try:
        assert (
            await client.async_instance_command("accessControl.openDoor", {}, {})
            is None
        )
        assert "accessControl.openDoor" not in fake_vto.methods
    finally:
        await client.async_close()


async def test_keepalive_sent(fake_vto):
    fake_vto.keep_alive_interval = 1
    client = make_client(fake_vto)
    await client.async_connect()
    try:
        await wait_for(lambda: "global.keepAlive" in fake_vto.methods, timeout=2.5)
        keepalive = next(
            m for m in fake_vto.received if m["method"] == "global.keepAlive"
        )
        assert keepalive["params"] == {"timeout": 1, "action": True}
    finally:
        await client.async_close()


async def test_keepalive_failure_closes(fake_vto):
    fake_vto.keep_alive_interval = 1
    fake_vto.handlers["global.keepAlive"] = lambda m: None
    client = make_client(fake_vto, keepalive_timeout=0.5)
    await client.async_connect()
    async with asyncio.timeout(3):
        await client.async_wait_closed()
    assert not client.connected


async def test_wait_closed_on_drop(fake_vto):
    fake_vto.handlers["test.never"] = lambda m: None
    client = make_client(fake_vto)
    await client.async_connect()
    pending = asyncio.ensure_future(
        client.async_command({"method": "test.never"}, timeout=5)
    )
    await wait_for(lambda: "test.never" in fake_vto.methods)
    fake_vto.drop_connections()
    async with asyncio.timeout(1):
        await client.async_wait_closed()
    assert not client.connected
    with pytest.raises(DahuaConnectionError):
        await pending
    with pytest.raises(DahuaConnectionError):
        await client.async_command({"method": "magicBox.getSystemInfo"})


async def test_wrong_proto_closes(fake_vto):
    client = make_client(fake_vto)
    await client.async_connect()
    fake_vto.send_raw(struct.pack("<QLLQQ", 0xDEAD, 0, 0, 2, 2) + b"{}")
    async with asyncio.timeout(1):
        await client.async_wait_closed()
    assert not client.connected


async def test_on_event_exception_does_not_disconnect(fake_vto):
    calls = []

    def boom(event):
        calls.append(event)
        raise RuntimeError("boom")

    client = DahuaVTOClient(
        "127.0.0.1", fake_vto.port, "admin", "secret", on_event=boom
    )
    await client.async_connect()
    try:
        fake_vto.push_event({"Code": "A"})
        fake_vto.push_event({"Code": "B"})
        await wait_for(lambda: len(calls) == 2)
        assert client.connected
    finally:
        await client.async_close()


async def test_close_is_idempotent(fake_vto):
    client = make_client(fake_vto)
    await client.async_connect()
    await client.async_close()
    await client.async_close()
    assert not client.connected


async def test_close_after_refused_connection_returns(socket_enabled):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    client = DahuaVTOClient("127.0.0.1", port, "a", "b", on_event=lambda e: None)
    with pytest.raises(DahuaConnectionError):
        await client.async_connect()
    async with asyncio.timeout(1):
        await client.async_close()
        await client.async_wait_closed()


async def test_cancel_during_connect_closes_session(fake_vto):
    async def slow_info(message):
        await asyncio.sleep(5)
        return {"result": True, "params": {}}

    fake_vto.handlers["magicBox.getSystemInfo"] = slow_info
    client = make_client(fake_vto)
    task = asyncio.ensure_future(client.async_connect())
    await wait_for(lambda: "magicBox.getSystemInfo" in fake_vto.methods)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not client.connected
    assert client._keepalive_task is None
    await wait_for(lambda: not fake_vto._writers, timeout=1)


async def test_bad_keepalive_interval_raises_connection_error(fake_vto):
    fake_vto.keep_alive_interval = "abc"
    client = make_client(fake_vto)
    with pytest.raises(DahuaConnectionError):
        await client.async_connect()
    assert not client.connected
    await wait_for(lambda: not fake_vto._writers, timeout=1)
