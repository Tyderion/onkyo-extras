"""Onkyo Extras: receiver settings the core onkyo integration does not expose."""

import asyncio

import aioonkyo
from aioonkyo import ReceiverInfo
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import DOMAIN, INTERVIEW_TIMEOUT, ONKYO_DOMAIN
from .coordinator import AudioSelectorCoordinator

PLATFORMS = [Platform.SELECT]

type OnkyoExtrasConfigEntry = ConfigEntry[AudioSelectorCoordinator]


async def async_interview(host: str) -> ReceiverInfo:
    """Ask the receiver for its model and identifier."""
    async with asyncio.timeout(INTERVIEW_TIMEOUT):
        return await aioonkyo.interview(host)


@callback
def async_onkyo_device(hass: HomeAssistant, identifier: str) -> dr.DeviceEntry | None:
    """Return the core onkyo integration's device for the receiver, if it has one.

    Core creates no device before home-assistant/core#183010; once it does,
    this integration's entities move onto that device.
    """
    onkyo_entry = hass.config_entries.async_entry_for_domain_unique_id(
        ONKYO_DOMAIN, identifier
    )
    if onkyo_entry is None:
        return None
    return dr.async_get(hass).async_get_device_by_identifier(
        (ONKYO_DOMAIN, identifier), onkyo_entry.entry_id
    )


async def async_setup_entry(hass: HomeAssistant, entry: OnkyoExtrasConfigEntry) -> bool:
    """Set up Onkyo Extras from a config entry."""
    host = entry.data[CONF_HOST]
    try:
        info = await async_interview(host)
    except (TimeoutError, OSError) as err:
        raise ConfigEntryNotReady(f"Receiver at {host} did not answer") from err

    coordinator = AudioSelectorCoordinator(hass, entry, info)
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Entities are on the onkyo device now if it exists, so this integration's
    # own device can go. Removing a device deletes the entities still on it,
    # so it is kept if any are (a platform that failed to set up, say).
    if async_onkyo_device(hass, info.identifier) is not None:
        dev_reg = dr.async_get(hass)
        own = dev_reg.async_get_device_by_identifier(
            (DOMAIN, info.identifier), entry.entry_id
        )
        if own is not None and not er.async_entries_for_device(
            er.async_get(hass), own.id, include_disabled_entities=True
        ):
            dev_reg.async_remove_device(own.id)

    coordinator.async_start()
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: OnkyoExtrasConfigEntry
) -> bool:
    """Unload a config entry; the connection task ends with it."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
