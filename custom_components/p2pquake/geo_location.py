"""p2pquake の地図（震源を geo_location で出す）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.location import distance as geo_distance

from .const import CONF_MAP_HOURS, DEFAULT_MAP_HOURS, SIGNAL_GEO

SOURCE = "p2pquake"
PRUNE_INTERVAL = timedelta(minutes=1)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    manager = GeoManager(hass, entry, async_add_entities)
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_GEO.format(entry.entry_id), manager.on_update)
    )
    entry.async_on_unload(async_track_time_interval(hass, manager.prune, PRUNE_INTERVAL))


def _fmt_mag(mag: float | None) -> str | None:
    return f"M{mag:.1f}" if mag is not None else None


def _join(*parts: str | None) -> str:
    return " ".join(p for p in parts if p)


class P2PQuakeGeoEvent(GeolocationEvent):
    """地図上の 1 点（地震情報の震源、または EEW の震源）。"""

    _attr_should_poll = False
    _attr_source = SOURCE
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, created: datetime) -> None:
        self.created = created
        self._attr_icon = "mdi:pulse"
        self._attr_extra_state_attributes = {}

    @callback
    def update_from(self, hass: HomeAssistant, kind: str, parsed: dict) -> None:
        lat, lon = parsed["latitude"], parsed["longitude"]
        self._attr_latitude = lat
        self._attr_longitude = lon
        self._attr_distance = round(
            geo_distance(hass.config.latitude, hass.config.longitude, lat, lon) / 1000, 1
        )
        attrs: dict[str, Any] = {
            "kind": kind,
            "origin_time": parsed.get("origin_time"),
            "depth_km": parsed.get("depth_km"),
            "magnitude": parsed.get("magnitude"),
        }
        if kind == "quake":
            attrs["max_scale_text"] = parsed.get("max_scale_text")
            self._attr_name = _join(_fmt_mag(parsed.get("magnitude")), parsed.get("hypocenter"), parsed.get("max_scale_text"))
            self._attr_icon = "mdi:pulse"
        else:
            attrs["event_id"] = parsed.get("event_id")
            attrs["serial"] = parsed.get("serial")
            self._attr_name = _join(
                "EEW",
                parsed.get("hypocenter"),
                "仮定震源" if parsed.get("assumed_hypocenter") else _fmt_mag(parsed.get("magnitude")),
            )
            attrs["assumed_hypocenter"] = parsed.get("assumed_hypocenter")
            self._attr_icon = "mdi:alarm-light"
        self._attr_extra_state_attributes = attrs


class GeoManager:
    """電文から点を作り、更新し、時間が過ぎたら消す。"""

    def __init__(self, hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
        self.hass = hass
        self.entry = entry
        self.add = async_add_entities
        self.events: dict[str, P2PQuakeGeoEvent] = {}

    @property
    def lifetime(self) -> timedelta:
        return timedelta(hours=self.entry.options.get(CONF_MAP_HOURS, DEFAULT_MAP_HOURS))

    @staticmethod
    def _key(kind: str, parsed: dict) -> str | None:
        if kind == "eew":
            return f"eew|{parsed.get('event_id')}" if parsed.get("event_id") else None
        origin = parsed.get("origin_time")
        if origin is None:
            return None
        return f"quake|{origin.isoformat()}|{parsed.get('hypocenter')}"

    @callback
    def on_update(self, kind: str, parsed: dict, backfill: bool) -> None:
        if kind not in ("quake", "eew"):
            return
        key = self._key(kind, parsed)
        if key is None:
            return
        if kind == "eew" and parsed.get("cancelled"):
            self._remove(key)
            return
        if parsed.get("latitude") is None or parsed.get("longitude") is None:
            return
        existing = self.events.get(key)
        if existing is not None:
            existing.update_from(self.hass, kind, parsed)
            if existing.hass is not None:
                existing.async_write_ha_state()
            return
        created = (parsed.get("message_time") if backfill else None) or dt_util.utcnow()
        if created + self.lifetime <= dt_util.utcnow():
            return
        entity = P2PQuakeGeoEvent(created)
        entity.update_from(self.hass, kind, parsed)
        self.events[key] = entity
        self.add([entity])

    @callback
    def _remove(self, key: str) -> None:
        entity = self.events.pop(key, None)
        if entity is not None and entity.hass is not None:
            self.hass.async_create_task(entity.async_remove(force_remove=True))

    @callback
    def prune(self, _now=None) -> None:
        limit = dt_util.utcnow() - self.lifetime
        for key in [k for k, e in self.events.items() if e.created <= limit]:
            self._remove(key)
