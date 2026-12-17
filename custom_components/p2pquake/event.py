"""見る場所の出来事（緊急地震速報・取消・地震情報）のイベントエンティティ。"""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .place_entity import PlaceEntity, place_subentries


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    for sid, sub in place_subentries(entry):
        async_add_entities([PlaceEvent(entry, sid, sub)], config_subentry_id=sid)


class PlaceEvent(PlaceEntity, EventEntity):
    """生の電文ごとに発火（試験報・取り直しでは出ない）。属性にゾーンからの distance_km を足す。"""

    suffix = "event"
    _attr_event_types = ["eew", "eew_cancel", "quake"]
    _attr_icon = "mdi:pulse"

    @callback
    def _on_signal(self, what: str, *args) -> None:
        if what != "event":
            return
        event_type, attrs = args
        data = dict(attrs)
        if event_type != "eew_cancel":
            data["distance_km"] = self.zone_distance_km(data.get("latitude"), data.get("longitude"))
        self._trigger_event(event_type, data)
        self.async_write_ha_state()
