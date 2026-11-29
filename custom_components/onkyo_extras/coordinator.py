"""Connection to the receiver and the Audio Selector state."""

import asyncio
from datetime import datetime
import logging

import aioonkyo
from aioonkyo import Instruction, Receiver, ReceiverInfo, Status, Zone, status
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import audio_selector
from .audio_selector import AudioSelector
from .const import IDLE_TIMEOUT, POWER_ON_QUERY_DELAY, RECONNECT_DELAY, REPLY_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class AudioSelectorCoordinator(DataUpdateCoordinator[AudioSelector | None]):
    """Holds one connection to the receiver and its Audio Selector.

    The setting is stored per input on the receiver, so it is queried again
    whenever the main zone changes input or powers on. Data is None while the
    value is unknown: disconnected, standby, or a code not in the list.

    A receiver that loses power sends no FIN, so a connection that stays silent
    for IDLE_TIMEOUT is probed with a query; no answer within REPLY_TIMEOUT
    counts as a dropped connection.
    """

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry, info: ReceiverInfo
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"onkyo_extras {info.host}",
            update_interval=None,
        )
        self.info = info
        self.data = None
        self.connected = False
        self._receiver: Receiver | None = None
        self._query_unsub: CALLBACK_TYPE | None = None
        config_entry.async_on_unload(self._cancel_delayed_query)

    @callback
    def async_start(self) -> None:
        """Start the connection loop for the lifetime of the config entry."""
        self.config_entry.async_create_background_task(
            self.hass, self._run(), f"onkyo_extras connection {self.info.host}"
        )

    async def _run(self) -> None:
        """Keep a connection open, reconnecting after any failure."""
        while True:
            try:
                async with aioonkyo.connect(self.info, retry=True) as receiver:
                    self._receiver = receiver
                    self.connected = True
                    _LOGGER.debug("Connected to %s", self.info.host)
                    await self._write(audio_selector.query())
                    self.async_update_listeners()
                    while (message := await self._read(receiver)) is not None:
                        await self._handle(message)
            except asyncio.CancelledError:
                raise
            except Exception:
                # aioonkyo re-raises unparsable messages after disconnecting,
                # so any error here means the connection is gone.
                _LOGGER.warning(
                    "Connection to %s failed, reconnecting",
                    self.info.host,
                    exc_info=True,
                )
            finally:
                self._receiver = None
                self.connected = False
                self._cancel_delayed_query()
                self.async_set_updated_data(None)
            await asyncio.sleep(RECONNECT_DELAY)

    async def _read(self, receiver: Receiver) -> Status | None:
        """Next message; raises TimeoutError when the receiver stopped answering."""
        try:
            async with asyncio.timeout(IDLE_TIMEOUT):
                return await receiver.read()
        except TimeoutError:
            pass
        await self._write(audio_selector.query())
        async with asyncio.timeout(REPLY_TIMEOUT):
            return await receiver.read()

    async def _handle(self, message: Status) -> None:
        """Process one message from the receiver."""
        match message:
            case status.Raw(raw_code=audio_selector.CODE, parameter=parameter):
                self.async_set_updated_data(AudioSelector.parse(parameter))
            case status.InputSource(zone=Zone.MAIN):
                await self._write(audio_selector.query())
            case status.Power(zone=Zone.MAIN, param=status.Power.Param.ON):
                self._query_delayed(POWER_ON_QUERY_DELAY)
            case status.Power(zone=Zone.MAIN):
                self._cancel_delayed_query()
                self.async_set_updated_data(None)

    async def async_select(self, value: AudioSelector) -> None:
        """Set the Audio Selector of the current input.

        The state follows the receiver's reply, not the request.
        """
        await self._write(audio_selector.command(value))

    async def _write(self, message: Instruction) -> None:
        """Write to the receiver; every failure surfaces as ConnectionError.

        aioonkyo raises its own OnkyoConnectionError, or RuntimeError once the
        receiver is closed but the read loop has not noticed yet.
        """
        if self._receiver is None:
            raise ConnectionError(f"Not connected to {self.info.host}")
        try:
            await self._receiver.write(message)
        except Exception as err:
            raise ConnectionError(f"Writing to {self.info.host} failed: {err}") from err

    @callback
    def _query_delayed(self, delay: float) -> None:
        """Query after a delay, restarting any pending one."""
        self._cancel_delayed_query()

        async def query(_now: datetime) -> None:
            self._query_unsub = None
            try:
                await self._write(audio_selector.query())
            except ConnectionError as err:
                # The read loop sees the dropped connection and reconnects.
                _LOGGER.debug("Delayed query skipped: %s", err)

        self._query_unsub = async_call_later(self.hass, delay, query)

    @callback
    def _cancel_delayed_query(self) -> None:
        if self._query_unsub is not None:
            self._query_unsub()
            self._query_unsub = None

    async def _async_update_data(self) -> AudioSelector | None:
        """Ask the receiver; the reply arrives as a pushed message."""
        try:
            await self._write(audio_selector.query())
        except ConnectionError as err:
            raise UpdateFailed(str(err)) from err
        return self.data
