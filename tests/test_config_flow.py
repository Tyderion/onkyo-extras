"""Tests for the config and options flows."""

from homeassistant.components.select import ATTR_OPTIONS
from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.onkyo_extras.audio_selector import ALL_OPTIONS
from custom_components.onkyo_extras.const import DOMAIN, OPTION_AUDIO_SELECTORS

from .conftest import ENTITY_ID, HOST, IDENTIFIER, MODEL, FakeReceiver, setup


async def test_pick_onkyo_entry(
    hass: HomeAssistant, receiver: FakeReceiver, onkyo_entry: MockConfigEntry
) -> None:
    """A receiver the onkyo integration knows is set up by picking it."""
    onkyo_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"onkyo_entry": onkyo_entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "audio_selectors"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {OPTION_AUDIO_SELECTORS: []}
    )
    assert result["errors"] == {OPTION_AUDIO_SELECTORS: "empty_selection"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {OPTION_AUDIO_SELECTORS: ["analog", "hdmi", "coax_optical"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == MODEL
    assert result["data"] == {CONF_HOST: HOST}
    assert result["options"] == {
        OPTION_AUDIO_SELECTORS: ["analog", "hdmi", "coax_optical"]
    }
    assert result["result"].unique_id == IDENTIFIER
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_OPTIONS] == [
        "analog",
        "hdmi",
        "coax_optical",
    ]


async def test_manual_without_onkyo_entry(
    hass: HomeAssistant, receiver: FakeReceiver
) -> None:
    """With no onkyo receiver to pick, the flow asks for the host."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "manual"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.99"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST}
    )
    assert result["step_id"] == "audio_selectors"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {OPTION_AUDIO_SELECTORS: ALL_OPTIONS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == IDENTIFIER


async def test_manual_from_list(
    hass: HomeAssistant, receiver: FakeReceiver, onkyo_entry: MockConfigEntry
) -> None:
    """The list also offers entering an address."""
    onkyo_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"onkyo_entry": "manual"}
    )
    assert result["step_id"] == "manual"


async def test_already_configured(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    onkyo_entry: MockConfigEntry,
    config_entry: MockConfigEntry,
) -> None:
    """A receiver with an entry is not offered again and aborts when entered."""
    onkyo_entry.add_to_hass(hass)
    config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "manual"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Options keep a non-empty subset of the values."""
    await setup(hass, config_entry)

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {OPTION_AUDIO_SELECTORS: []}
    )
    assert result["errors"] == {OPTION_AUDIO_SELECTORS: "empty_selection"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {OPTION_AUDIO_SELECTORS: ["analog", "hdmi"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert config_entry.options == {OPTION_AUDIO_SELECTORS: ["analog", "hdmi"]}
    state = hass.states.get(ENTITY_ID)
    assert state.attributes[ATTR_OPTIONS] == ["analog", "hdmi"]


async def test_choice_gone_before_submit(
    hass: HomeAssistant, receiver: FakeReceiver, onkyo_entry: MockConfigEntry
) -> None:
    """A receiver removed after the form was shown sends the flow back, no crash."""
    onkyo_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.config_entries.async_remove(onkyo_entry.entry_id)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"onkyo_entry": onkyo_entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"


async def test_ignored_onkyo_entry_not_offered(
    hass: HomeAssistant, receiver: FakeReceiver
) -> None:
    """An onkyo discovery the user ignored has no host and is not offered."""
    MockConfigEntry(
        domain="onkyo", unique_id=IDENTIFIER, data={}, source=SOURCE_IGNORE
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "manual"
