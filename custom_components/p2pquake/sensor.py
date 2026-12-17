"""p2pquake のセンサー。"""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_SANDBOX, SIGNAL_STATUS, TSUNAMI_LEVELS
from .entity import P2PQuakeEntity, attrs_from


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(
        [
            SummarySensor(entry, "p2p_earthquake_jp", "quake", "mdi:earth"),
            TsunamiSensor(entry),
            SummarySensor(entry, "p2p_eew_jp", "eew", "mdi:alarm-light"),
            EewDetectionSensor(entry),
            SummarySensor(entry, "p2p_userquake_evaluation", "userquake", "mdi:account-group"),
            ConnectionSensor(entry),
        ]
    )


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
