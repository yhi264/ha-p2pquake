"""P2P地震情報 統合（v0.6）。"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .area import load_area_names
from .client import P2PQuakeClient
from .const import (
    CONF_AREAS,
    CONF_PREFS,
    CONF_SANDBOX,
    SUBENTRY_PLACE,
    HISTORY_URL,
    JMA_TSUNAMI_URL,
    SANDBOX_HISTORY_URL,
    SANDBOX_JMA_TSUNAMI_URL,
    SANDBOX_WS_URL,
    WS_URL,
)
from .entity import HUB_IDENTIFIER, HUB_MANUFACTURER, HUB_MODEL, HUB_NAME
from .hub import P2PQuakeHub
from .place import PlaceTracker

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.GEO_LOCATION, Platform.EVENT]


@dataclass
class P2PQuakeData:
    """entry.runtime_data に置くもの。"""

    hub: P2PQuakeHub
    client: P2PQuakeClient
    task: asyncio.Task | None = None
    places: dict[str, PlaceTracker] = field(default_factory=dict)
    hub_device_id: str | None = None


type P2PQuakeConfigEntry = ConfigEntry[P2PQuakeData]


async def async_setup_entry(hass: HomeAssistant, entry: P2PQuakeConfigEntry) -> bool:
    """entry をセットアップし、受信を 1 本だけ起動する。"""
    area_names = await hass.async_add_executor_job(load_area_names)
    hub = P2PQuakeHub(hass, entry.entry_id, area_names)
    sandbox = entry.options.get(CONF_SANDBOX, False)

    @callback
    def on_status(connected: bool) -> None:
        hub.set_status(connected, client.last_received)

    client = P2PQuakeClient(
        async_get_clientsession(hass),
        SANDBOX_WS_URL if sandbox else WS_URL,
        SANDBOX_HISTORY_URL if sandbox else HISTORY_URL,
        hub.handle,
        on_status,
        hub.handle_backfill,
        tsunami_url=SANDBOX_JMA_TSUNAMI_URL if sandbox else JMA_TSUNAMI_URL,
    )
    # Register the hub device first so places can link to it by device id
    hub_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={HUB_IDENTIFIER},
        name=HUB_NAME,
        manufacturer=HUB_MANUFACTURER,
        model=HUB_MODEL,
    )
    entry.runtime_data = P2PQuakeData(hub=hub, client=client, hub_device_id=hub_device.id)
    for subentry_id, subentry in entry.subentries.items():
        if subentry.subentry_type != SUBENTRY_PLACE:
            continue
        tracker = PlaceTracker(
            hass, entry.entry_id, subentry_id,
            set(subentry.data.get(CONF_AREAS, [])), set(subentry.data.get(CONF_PREFS, [])),
        )
        tracker.async_start()
        entry.runtime_data.places[subentry_id] = tracker
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.runtime_data.task = entry.async_create_background_task(hass, client.run(), "p2pquake_ws")
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: P2PQuakeConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: P2PQuakeConfigEntry) -> bool:
    """受信を止めてからプラットフォームを外す。"""
    task = entry.runtime_data.task
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    for tracker in entry.runtime_data.places.values():
        tracker.async_shutdown()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
