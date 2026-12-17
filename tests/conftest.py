"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    yield


@pytest.fixture
async def fake_vto(socket_enabled):
    """A running fake VTO on 127.0.0.1."""
    from .fake_vto import FakeVTO

    vto = FakeVTO()
    await vto.start()
    yield vto
    await vto.stop()
