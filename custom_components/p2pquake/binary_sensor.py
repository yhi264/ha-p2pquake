"""p2pquake の「発表中」の二値センサー。"""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .const import EEW_ACTIVE_SECONDS
from .entity import P2PQuakeEntity
from .place_entity import PlaceEntity, place_subentries, remove_place_entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([TsunamiActive(entry), EewActive(entry)])
    for sid, sub in place_subentries(entry):
        if entry.runtime_data.places[sid].has_areas:
            async_add_entities([PlaceEewTarget(entry, sid, sub)], config_subentry_id=sid)
        else:
            remove_place_entity(hass, "binary_sensor", sid, PlaceEewTarget.suffix)


class TsunamiActive(P2PQuakeEntity, BinarySensorEntity):
    """最新の津波予報が解除でなく、予報区があれば on。"""

    kind = "tsunami"
    _attr_device_class = BinarySensorDeviceClass.SAFETY
    _attr_icon = "mdi:tsunami"

    def __init__(self, entry) -> None:
        super().__init__(entry, "binary_sensor", "p2p_tsunami_active")
        self._attr_is_on = False

    def _restore(self, last: State) -> None:
        self._attr_is_on = last.state == "on"
        self._attr_extra_state_attributes = self.restored_attrs(last)

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        self._attr_is_on = parsed["level"] != "none"
        self._attr_extra_state_attributes = {"level": parsed["level"]}


class EewActive(P2PQuakeEntity, BinarySensorEntity):
    """緊急地震速報（警報）を受けてから 180 秒、または取消まで on。取り直しでは on にしない。"""

    kind = "eew"
    restore = False
    _attr_device_class = BinarySensorDeviceClass.SAFETY
    _attr_icon = "mdi:alarm-light"

    def __init__(self, entry) -> None:
        super().__init__(entry, "binary_sensor", "p2p_eew_active")
        self._attr_is_on = False
        self._active: dict[str, Callable[[], None]] = {}
        self._latest: dict[str, dict] = {}

    async def async_added_to_hass(self) -> None:
        # Do not apply hub.latest on start: it is never "live"
        self.async_on_remove(self._cancel_all)
        await super().async_added_to_hass()

    @callback
    def _cancel_all(self) -> None:
        for unsub in self._active.values():
            unsub()
        self._active.clear()

    def _restore(self, last: State) -> None:  # pragma: no cover - restore disabled
        pass

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        if backfill:
            return
        event_id = parsed.get("event_id") or parsed.get("id")
        if event_id in self._active:
            self._active.pop(event_id)()
            self._latest.pop(event_id, None)
        if not parsed.get("cancelled"):

            @callback
            def _expire(_now, eid=event_id) -> None:
                self._active.pop(eid, None)
                self._latest.pop(eid, None)
                self._refresh()
                self.async_write_ha_state()

            self._active[event_id] = async_call_later(self.hass, EEW_ACTIVE_SECONDS, _expire)
            self._latest[event_id] = parsed
        self._refresh()

    @callback
    def _refresh(self) -> None:
        self._attr_is_on = bool(self._active)
        if self._latest:
            newest = next(reversed(self._latest.values()))
            self._attr_extra_state_attributes = {
                "event_id": newest.get("event_id"),
                "prefs": newest.get("prefs", []),
            }
        else:
            self._attr_extra_state_attributes = {}


class PlaceEewTarget(PlaceEntity, BinarySensorEntity):
    """見る場所が緊急地震速報（警報）の対象なら on（180 秒、または取消・続報で外れるまで）。"""

    suffix = "eew_target"
    _attr_device_class = BinarySensorDeviceClass.SAFETY
    _attr_icon = "mdi:alarm-light"

    @property
    def is_on(self) -> bool:
        return self.tracker.target_on

    @property
    def extra_state_attributes(self) -> dict:
        t = self.tracker.target
        if t is None:
            return {}
        return {"event_id": t["event_id"], "matched": t["matched"], "arrival_time": t["arrival_time"]}
