"""p2pquake のセンサー。"""

from __future__ import annotations

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import CONF_SANDBOX, PREDICTED_OPTIONS, SIGNAL_STATUS, TSUNAMI_LEVELS
from .entity import P2PQuakeEntity, attrs_from
from .parse import merge_quake
from .place_entity import PlaceEntity, place_subentries, remove_place_entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(
        [
            QuakeSensor(entry),
            TsunamiSensor(entry),
            SummarySensor(entry, "p2p_eew_jp", "eew", "mdi:alarm-light"),
            EewDetectionSensor(entry),
            SummarySensor(entry, "p2p_userquake_evaluation", "userquake", "mdi:account-group"),
            ConnectionSensor(entry),
        ]
    )
    for sid, sub in place_subentries(entry):
        entities: list[SensorEntity] = [PlaceDistance(entry, sid, sub)]
        if entry.runtime_data.places[sid].has_areas:
            entities.insert(0, PlacePredictedScale(entry, sid, sub))
        else:
            remove_place_entity(hass, "sensor", sid, PlacePredictedScale.suffix)
        async_add_entities(entities, config_subentry_id=sid)


class _Sensor(P2PQuakeEntity, SensorEntity):
    def __init__(self, entry, unique_id: str) -> None:
        super().__init__(entry, "sensor", unique_id)


class SummarySensor(_Sensor):
    """状態が要約の文字列のセンサー（地震情報・EEW・地震感知情報）。"""

    def __init__(self, entry, unique_id: str, kind: str, icon: str) -> None:
        super().__init__(entry, unique_id)
        self.kind = kind
        self._attr_icon = icon

    def _restore(self, last: State) -> None:
        self._attr_native_value = last.state
        self._attr_extra_state_attributes = self.restored_attrs(last)

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        self._attr_native_value = parsed["summary"][:255]
        self._attr_extra_state_attributes = attrs_from(parsed)


class QuakeSensor(SummarySensor):
    """地震情報。同じ地震の 551 を重ね、その電文に無い値（震度速報の震源・津波など）で前の値を消さない。"""

    def __init__(self, entry) -> None:
        super().__init__(entry, "p2p_earthquake_jp", "quake", "mdi:earth")
        self._quake: dict | None = None

    def _restore(self, last: State) -> None:
        super()._restore(last)
        self._quake = dict(self._attr_extra_state_attributes)

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        self._quake = merge_quake(self._quake, parsed)
        super()._apply(self._quake, backfill)


class TsunamiSensor(_Sensor):
    """最も重い津波予報の種類（enum）。"""

    kind = "tsunami"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(TSUNAMI_LEVELS)
    _attr_icon = "mdi:tsunami"

    def __init__(self, entry) -> None:
        super().__init__(entry, "p2p_tsunami_jp")

    def _restore(self, last: State) -> None:
        if last.state in TSUNAMI_LEVELS:
            self._attr_native_value = last.state
            self._attr_extra_state_attributes = self.restored_attrs(last)

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        self._attr_native_value = parsed["level"]
        self._attr_extra_state_attributes = attrs_from(parsed)


class EewDetectionSensor(_Sensor):
    """緊急地震速報の発表検出（554）の時刻。"""

    kind = "eew_detection"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:access-point"

    def __init__(self, entry) -> None:
        super().__init__(entry, "p2p_eew_detection")

    def _restore(self, last: State) -> None:
        self._attr_native_value = dt_util.parse_datetime(last.state)
        self._attr_extra_state_attributes = self.restored_attrs(last)

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        self._attr_native_value = parsed["time"]
        self._attr_extra_state_attributes = {"type": parsed.get("type")}


class ConnectionSensor(_Sensor):
    """WebSocket の接続状態（復元しない）。"""

    restore = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["connected", "disconnected"]
    _attr_icon = "mdi:lan-connect"

    def __init__(self, entry) -> None:
        super().__init__(entry, "p2p_connection_status_sensor")
        self._attr_native_value = "disconnected"
        self._attr_extra_state_attributes = {
            "last_received": None,
            "endpoint": "sandbox" if entry.options.get(CONF_SANDBOX) else "production",
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATUS.format(self._entry.entry_id), self._on_status
            )
        )

    @callback
    def _on_status(self, connected: bool, last_received) -> None:
        self._attr_native_value = "connected" if connected else "disconnected"
        self._attr_extra_state_attributes = {
            **self._attr_extra_state_attributes,
            "last_received": last_received,
        }
        self.async_write_ha_state()


class PlacePredictedScale(PlaceEntity, SensorEntity):
    """見る場所の予想震度（対象中の最も新しい報。対象外は none）。"""

    suffix = "predicted_scale"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = PREDICTED_OPTIONS
    _attr_icon = "mdi:chart-bell-curve"

    @property
    def native_value(self) -> str:
        return self.tracker.predicted_key

    @property
    def extra_state_attributes(self) -> dict:
        t = self.tracker.target
        if t is None:
            return {}
        return {k: t[k] for k in ("scale_from", "scale_to", "arrival_time", "kind_code", "event_id")}


class PlaceDistance(PlaceEntity, RestoreSensor):
    """ゾーンの中心から最新の震源（緊急地震速報か地震情報）までの距離。"""

    suffix = "distance"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:map-marker-distance"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._zone:
            # Zone removed or moved: rewrite availability and distance now
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._zone], self._on_zone_change)
            )
        last = await self.async_get_last_state()
        if last is None or last.attributes.get("endpoint") != self._endpoint:
            return
        a = last.attributes
        t = dt_util.parse_datetime(a["time"]) if isinstance(a.get("time"), str) else a.get("time")
        if a.get("latitude") is None or a.get("longitude") is None or t is None:
            return
        self.tracker.restore_hypocenter(
            {k: a.get(k) for k in ("source", "latitude", "longitude", "hypocenter", "magnitude", "max_scale", "event_id")}
            | {"time": t}
        )

    @callback
    def _on_zone_change(self, _event) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.zone_available

    @property
    def native_value(self) -> float | None:
        h = self.tracker.hypocenter
        return None if h is None else self.zone_distance_km(h["latitude"], h["longitude"])

    @property
    def extra_state_attributes(self) -> dict:
        h = self.tracker.hypocenter
        return {**(h or {}), "endpoint": self._endpoint}
