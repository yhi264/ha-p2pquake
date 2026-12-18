"""見る場所のエンティティの共通基底（場所ごとのデバイス・SIGNAL_PLACE の購読・ゾーンからの距離）。"""

from __future__ import annotations

import dataclasses

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.util.location import distance

from .const import CONF_SANDBOX, CONF_ZONE, DOMAIN, SIGNAL_PLACE, SUBENTRY_PLACE
from .entity import HUB_IDENTIFIER

def supports_via_device_id(cls) -> bool:
    """DeviceInfo が via_device_id を持つか（HA 2026.8 の TypedDict から。後の版は dataclass）。"""
    if dataclasses.is_dataclass(cls):
        return "via_device_id" in {f.name for f in dataclasses.fields(cls)}
    return "via_device_id" in getattr(cls, "__annotations__", {})


# HA 2026.8+ links devices by registry id (via_device_id); the identifier tuple
# (via_device) is deprecated and removed in 2027.8. Older HA only knows via_device.
_HAS_VIA_DEVICE_ID = supports_via_device_id(DeviceInfo)


def _via_hub(entry) -> dict:
    """地点のデバイスを親（P2P地震情報）につなぐ DeviceInfo の引数。"""
    hub_device_id = getattr(entry.runtime_data, "hub_device_id", None)
    if _HAS_VIA_DEVICE_ID:
        return {"via_device_id": hub_device_id} if hub_device_id else {}
    return {"via_device": HUB_IDENTIFIER}


def place_subentries(entry):
    """entry の見る場所（subentry_id, subentry）。"""
    return [(sid, sub) for sid, sub in entry.subentries.items() if sub.subentry_type == SUBENTRY_PLACE]


def remove_place_entity(hass, platform: str, subentry_id: str, suffix: str) -> None:
    """作らなくなった場所のエンティティを登録簿から消す（区域を空にする再設定のあと）。"""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id(platform, DOMAIN, f"{subentry_id}_{suffix}")
    if entity_id is not None:
        reg.async_remove(entity_id)


class PlaceEntity(Entity):
    """1 つの見る場所に属するエンティティ。"""

    _attr_has_entity_name = True
    _attr_should_poll = False
    suffix: str = ""

    def __init__(self, entry, subentry_id: str, subentry) -> None:
        self._entry = entry
        self._subentry_id = subentry_id
        self._zone = subentry.data.get(CONF_ZONE)
        self._attr_unique_id = f"{subentry_id}_{self.suffix}"
        self._attr_translation_key = f"place_{self.suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry_id)},
            name=subentry.title,
            manufacturer="P2PQuake",
            model="Place",
            **_via_hub(entry),
        )
        self._endpoint = "sandbox" if entry.options.get(CONF_SANDBOX) else "production"

    @property
    def tracker(self):
        return self._entry.runtime_data.places[self._subentry_id]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_PLACE.format(self._entry.entry_id, self._subentry_id), self._on_signal
            )
        )

    @callback
    def _on_signal(self, what: str, *args) -> None:
        if what == "state":
            self.async_write_ha_state()

    def zone_distance_km(self, lat: float | None, lon: float | None) -> float | None:
        """ゾーンの中心から (lat, lon) までの距離（km、小数 1 桁）。ゾーンか座標が無ければ None。"""
        zone = self.hass.states.get(self._zone) if self._zone else None
        if zone is None or lat is None or lon is None:
            return None
        zlat, zlon = zone.attributes.get("latitude"), zone.attributes.get("longitude")
        if zlat is None or zlon is None:
            return None
        d = distance(zlat, zlon, lat, lon)
        return None if d is None else round(d / 1000, 1)

    @property
    def zone_available(self) -> bool:
        return bool(self._zone) and self.hass.states.get(self._zone) is not None
