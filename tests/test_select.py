"""Tests for the Audio Selector select entity."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from aioonkyo import InputSourceParam, instruction, status
from aioonkyo.protocol import OnkyoConnectionError
from homeassistant.components.select import (
    ATTR_OPTION,
    ATTR_OPTIONS,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.onkyo_extras.audio_selector import QUERY, AudioSelector
from custom_components.onkyo_extras.const import OPTION_AUDIO_SELECTORS

from .conftest import ENTITY_ID, FakeReceiver, input_source, power, setup

ALL_OPTIONS = [
    "auto",
    "multichannel",
    "analog",
    "ilink",
    "hdmi",
    "coax_optical",
    "balance",
    "arc",
    "none",
]


def sla(parameter: bytes) -> status.Raw:
    """Audio Selector status as aioonkyo delivers it."""
    return status.Raw(b"SLA", parameter)


async def test_queries_on_connect(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """The selector is queried as soon as the connection is up."""
    await setup(hass, config_entry)

    assert receiver.written == [QUERY]
    state = hass.states.get(ENTITY_ID)
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_OPTIONS] == ALL_OPTIONS


@pytest.mark.parametrize(
    ("parameter", "expected"),
    [
        (b"00", "auto"),
        (b"02", "analog"),
        (b"04", "hdmi"),
        (b"0F", "none"),
        (b"0f", "none"),
        (b"N/A", STATE_UNKNOWN),
        (b"99", STATE_UNKNOWN),
    ],
)
async def test_state_follows_receiver(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    parameter: bytes,
    expected: str,
) -> None:
    """The state is the reported value; N/A or an unknown code is unknown."""
    await setup(hass, config_entry)
    await receiver.receive(hass, sla(b"04"))
    await receiver.receive(hass, sla(parameter))

    assert hass.states.get(ENTITY_ID).state == expected


async def test_select_option_writes_code(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Selecting an option writes SLA with its code; state waits for the reply."""
    await setup(hass, config_entry)
    await receiver.receive(hass, sla(b"02"))

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "hdmi"},
        blocking=True,
    )

    assert receiver.written[-1] == instruction.Raw(b"SLA", b"04")
    assert hass.states.get(ENTITY_ID).state == "analog"
    await receiver.receive(hass, sla(b"04"))
    assert hass.states.get(ENTITY_ID).state == "hdmi"


async def test_requery_on_input_change(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """The setting is per input, so an input change triggers a query."""
    await setup(hass, config_entry)
    receiver.written.clear()

    await receiver.receive(hass, input_source(InputSourceParam.VIDEO6_PC))

    assert receiver.written == [QUERY]


async def test_requery_after_power_on(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """After power-on the query waits until the receiver can answer."""
    await setup(hass, config_entry)
    receiver.written.clear()

    await receiver.receive(hass, power(status.Power.Param.ON))
    assert receiver.written == []

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    assert receiver.written == [QUERY]


async def test_trimmed_options_keep_current_value(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Hidden values stay out of the options unless the receiver reports one."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={OPTION_AUDIO_SELECTORS: ["analog", "hdmi"]}
    )
    await setup(hass, config_entry)

    await receiver.receive(hass, sla(b"02"))
    assert hass.states.get(ENTITY_ID).attributes[ATTR_OPTIONS] == ["analog", "hdmi"]

    await receiver.receive(hass, sla(b"07"))
    state = hass.states.get(ENTITY_ID)
    assert state.state == "arc"
    assert state.attributes[ATTR_OPTIONS] == ["analog", "hdmi", "arc"]


@pytest.mark.parametrize(
    "failure", [None, ValueError("unparsable message")], ids=["disconnect", "error"]
)
async def test_reconnects(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    failure: Exception | None,
) -> None:
    """A dropped connection or a read error reconnects and queries again."""
    await setup(hass, config_entry)
    await receiver.receive(hass, sla(b"02"))
    receiver.written.clear()

    await receiver.receive(hass, failure)

    assert receiver.connects == 2
    assert receiver.written == [QUERY]
    assert hass.states.get(ENTITY_ID).state == STATE_UNKNOWN
    await receiver.receive(hass, sla(b"02"))
    assert hass.states.get(ENTITY_ID).state == "analog"


async def test_unknown_in_standby(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Standby drops the last input's value instead of keeping it."""
    await setup(hass, config_entry)
    await receiver.receive(hass, sla(b"02"))

    await receiver.receive(hass, power(status.Power.Param.STANDBY))

    assert hass.states.get(ENTITY_ID).state == STATE_UNKNOWN


async def test_unavailable_until_reconnected(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Between a drop and the reconnect the entity is unavailable and writes nothing."""
    await setup(hass, config_entry)
    await receiver.receive(hass, sla(b"02"))
    receiver.connect_allowed.clear()

    await receiver.receive(hass, None)
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE

    receiver.written.clear()
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "hdmi"},
        blocking=True,
    )
    assert receiver.written == []
    with pytest.raises(ConnectionError):
        await config_entry.runtime_data.async_select(AudioSelector.HDMI)

    receiver.connect_allowed.set()
    await receiver.receive(hass, sla(b"02"))
    assert hass.states.get(ENTITY_ID).state == "analog"


@pytest.mark.parametrize(
    "error",
    [OnkyoConnectionError("gone"), RuntimeError("closed")],
    ids=["connection", "closed"],
)
async def test_write_failure_is_a_service_error(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    error: Exception,
) -> None:
    """A write that fails mid-drop reaches the caller as a HomeAssistantError."""
    await setup(hass, config_entry)
    receiver.write_error = error

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "hdmi"},
            blocking=True,
        )


async def test_delayed_query_failure_is_quiet(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A power-on query that cannot be written leaves no stray task error."""
    await setup(hass, config_entry)
    await receiver.receive(hass, power(status.Power.Param.ON))
    receiver.write_error = OnkyoConnectionError("gone")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()

    assert "Error doing job" not in caplog.text
    assert "never retrieved" not in caplog.text


async def test_quiet_connection_is_probed_and_kept(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """A quiet line gets queries, but no reply is no reason to drop it."""
    with patch("custom_components.onkyo_extras.coordinator.IDLE_TIMEOUT", 0.01):
        await setup(hass, config_entry)
        receiver.written.clear()
        await asyncio.sleep(0.05)

    assert receiver.written.count(QUERY) >= 2
    assert receiver.connects == 1
    assert hass.states.get(ENTITY_ID).state != STATE_UNAVAILABLE


async def test_failed_probe_reconnects(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """A probe the kernel cannot deliver ends the connection, which reconnects."""
    with patch("custom_components.onkyo_extras.coordinator.IDLE_TIMEOUT", 0.01):
        await setup(hass, config_entry)
        receiver.write_error = OnkyoConnectionError("timed out")
        await asyncio.sleep(0.05)
        receiver.write_error = None
        await asyncio.sleep(0.05)

    assert receiver.connects >= 2
    assert hass.states.get(ENTITY_ID).state != STATE_UNAVAILABLE


async def test_answered_probe_keeps_connection(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """A probe that gets an answer keeps the connection and updates the state."""
    with patch("custom_components.onkyo_extras.coordinator.IDLE_TIMEOUT", 0.01):
        await setup(hass, config_entry)
        await asyncio.sleep(0.05)
        await receiver.receive(hass, sla(b"04"))

    assert receiver.connects == 1
    assert hass.states.get(ENTITY_ID).state == "hdmi"


async def test_typed_sla_status_is_read(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """A later aioonkyo that types SLA still updates the state."""
    await setup(hass, config_entry)
    typed = SimpleNamespace(code=SimpleNamespace(raw=b"SLA"), parameter=b"04")

    await receiver.receive(hass, typed)

    assert hass.states.get(ENTITY_ID).state == "hdmi"
