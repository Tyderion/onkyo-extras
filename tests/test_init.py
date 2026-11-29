"""Tests for setup and the device the entity sits on."""

from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.onkyo_extras.const import DOMAIN

from .conftest import ENTITY_ID, IDENTIFIER, MODEL, FakeReceiver, setup


async def test_not_ready_when_receiver_silent(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """A receiver that does not answer the interview retries later."""
    config_entry.add_to_hass(hass)
    with patch("aioonkyo.interview", side_effect=TimeoutError):
        await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(
    hass: HomeAssistant, receiver: FakeReceiver, config_entry: MockConfigEntry
) -> None:
    """Unloading ends the entry cleanly."""
    await setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_own_device_without_onkyo_device(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    onkyo_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Before core has a device (core#183010), the entity gets its own."""
    onkyo_entry.add_to_hass(hass)
    await setup(hass, config_entry)

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, IDENTIFIER), config_entry.entry_id
    )
    assert device is not None
    assert device.name == MODEL
    assert entity_registry.async_get(ENTITY_ID).device_id == device.id


async def test_links_to_onkyo_device(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    onkyo_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """With core's device present, the entity sits on it and no own device exists."""
    onkyo_entry.add_to_hass(hass)
    onkyo_device = device_registry.async_get_or_create(
        config_entry_id=onkyo_entry.entry_id,
        identifiers={("onkyo", IDENTIFIER)},
        name=MODEL,
    )
    await setup(hass, config_entry)

    assert entity_registry.async_get(ENTITY_ID).device_id == onkyo_device.id
    assert not dr.async_entries_for_config_entry(device_registry, config_entry.entry_id)


async def test_moves_to_onkyo_device_once_it_exists(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    onkyo_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """When core gains a device, the next load moves the entity and drops ours.

    The entity keeps its registry entry, so its ID and customizations survive.
    """
    onkyo_entry.add_to_hass(hass)
    await setup(hass, config_entry)
    before = entity_registry.async_get(ENTITY_ID)
    entity_registry.async_update_entity(ENTITY_ID, name="Receiver input audio")

    onkyo_device = device_registry.async_get_or_create(
        config_entry_id=onkyo_entry.entry_id,
        identifiers={("onkyo", IDENTIFIER)},
        name=MODEL,
    )
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    after = entity_registry.async_get(ENTITY_ID)
    assert after.id == before.id
    assert after.name == "Receiver input audio"
    assert after.device_id == onkyo_device.id
    assert not dr.async_entries_for_config_entry(device_registry, config_entry.entry_id)
    assert hass.states.get(ENTITY_ID) is not None


async def test_own_device_kept_while_an_entity_is_on_it(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    config_entry: MockConfigEntry,
    onkyo_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The own device is not removed while an entity still sits on it.

    Removing it would delete that entity's registry entry.
    """
    onkyo_entry.add_to_hass(hass)
    config_entry.add_to_hass(hass)
    own = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={(DOMAIN, IDENTIFIER)}
    )
    stranded = entity_registry.async_get_or_create(
        "select", DOMAIN, "stranded", config_entry=config_entry, device_id=own.id
    )
    device_registry.async_get_or_create(
        config_entry_id=onkyo_entry.entry_id, identifiers={("onkyo", IDENTIFIER)}
    )

    await setup(hass, config_entry)

    assert device_registry.async_get(own.id) is not None
    assert entity_registry.async_get(stranded.entity_id) is not None
