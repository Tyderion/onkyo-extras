"""Fixtures for Onkyo Extras tests."""

import asyncio
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from unittest.mock import patch

from aioonkyo import Code, Instruction, Kind, ReceiverInfo, Status, Zone, status
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.onkyo_extras.const import DOMAIN

HOST = "192.0.2.10"
IDENTIFIER = "0009B0123456"
MODEL = "TX-NR7100"
INFO = ReceiverInfo(host=HOST, ip=HOST, model_name=MODEL, identifier=IDENTIFIER)
ENTITY_ID = "select.tx_nr7100_audio_selector"


def power_on() -> status.Power:
    """Main zone power-on status."""
    return status.Power(
        Code.from_kind_zone(Kind.POWER, Zone.MAIN), None, status.Power.Param.ON
    )


def input_source(param: status.InputSource.Param) -> status.InputSource:
    """Main zone input-source status."""
    return status.InputSource(
        Code.from_kind_zone(Kind.INPUT_SOURCE, Zone.MAIN), None, param
    )


class FakeReceiver:
    """Receiver whose reads come from a queue and whose writes are recorded.

    Putting None into the queue disconnects; an exception instance is raised
    from read(), as aioonkyo does for messages it cannot parse.
    """

    def __init__(self) -> None:
        """Initialize."""
        self.messages: asyncio.Queue[Status | Exception | None] = asyncio.Queue()
        self.written: list[Instruction] = []
        self.connects = 0
        # Writes raise this when set, as aioonkyo does on a dropped connection.
        self.write_error: Exception | None = None
        # Cleared, connect() waits, so the disconnected state can be observed.
        self.connect_allowed = asyncio.Event()
        self.connect_allowed.set()

    async def read(self) -> Status | None:
        """Next message."""
        message = await self.messages.get()
        if isinstance(message, Exception):
            raise message
        return message

    async def write(self, message: Instruction) -> None:
        """Record a write, or fail like aioonkyo."""
        if self.write_error is not None:
            raise self.write_error
        self.written.append(message)

    async def receive(
        self, hass: HomeAssistant, *messages: Status | Exception | None
    ) -> None:
        """Deliver messages and let the integration process them."""
        for message in messages:
            self.messages.put_nowait(message)
            # The read loop is a background task, which async_block_till_done
            # does not wait for; a reconnect takes several loop turns.
            for _ in range(10):
                await asyncio.sleep(0)
            await hass.async_block_till_done()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components in every test."""


@pytest.fixture
def receiver() -> Generator[FakeReceiver]:
    """Patch aioonkyo so the integration talks to a FakeReceiver."""
    fake = FakeReceiver()

    @asynccontextmanager
    async def connect(info: ReceiverInfo, **_: object) -> AsyncGenerator[FakeReceiver]:
        await fake.connect_allowed.wait()
        fake.connects += 1
        yield fake

    async def interview(host: str) -> ReceiverInfo:
        if host != HOST:
            raise TimeoutError
        return INFO

    with (
        patch("aioonkyo.connect", connect),
        patch("aioonkyo.interview", interview),
        patch("custom_components.onkyo_extras.coordinator.RECONNECT_DELAY", 0),
    ):
        yield fake


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Onkyo Extras config entry for the receiver."""
    return MockConfigEntry(
        domain=DOMAIN, title=MODEL, unique_id=IDENTIFIER, data={CONF_HOST: HOST}
    )


@pytest.fixture
def onkyo_entry() -> MockConfigEntry:
    """Core onkyo config entry for the same receiver."""
    return MockConfigEntry(
        domain="onkyo", title=MODEL, unique_id=IDENTIFIER, data={CONF_HOST: HOST}
    )


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add and set up a config entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
