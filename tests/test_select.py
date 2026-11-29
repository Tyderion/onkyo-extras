"""Tests for the Audio Selector select entity."""

from datetime import timedelta

from aioonkyo import InputSourceParam, instruction, status
from homeassistant.components.select import (
    ATTR_OPTION,
    ATTR_OPTIONS,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.onkyo_extras.audio_selector import AudioSelector
from custom_components.onkyo_extras.const import OPTION_AUDIO_SELECTORS

from .conftest import ENTITY_ID, FakeReceiver, input_source, power_on, setup

QUERY = instruction.Raw(b"SLA", b"QSTN")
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

    await receiver.receive(hass, power_on())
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


async def test_unavailable_while_disconnected(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """While no connection is up the entity is unavailable and nothing is written."""
    await setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    coordinator.connected = False
    coordinator._receiver = None
    coordinator.async_update_listeners()
    receiver.written.clear()

    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "hdmi"},
        blocking=True,
    )
    assert receiver.written == []
    with pytest.raises(ConnectionError):
        await coordinator.async_select(AudioSelector.HDMI)
