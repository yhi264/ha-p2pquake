"""p2pquake のエンティティの共通基底。"""

from __future__ import annotations

from typing import Any

from homeassistant.core import State, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import CONF_SANDBOX, DOMAIN, SIGNAL_UPDATE

HUB_IDENTIFIER = (DOMAIN, "p2pquake_ws")
HUB_NAME = "P2P地震情報"
HUB_MANUFACTURER = "P2PQuake"
HUB_MODEL = "WebSocket API v2"

DEVICE_INFO = DeviceInfo(
    identifiers={HUB_IDENTIFIER},
    name=HUB_NAME,
    manufacturer=HUB_MANUFACTURER,
    model=HUB_MODEL,
)

# Attributes HA adds itself; never restored as ours
_HA_ATTRS = {
    "friendly_name",
    "icon",
    "device_class",
    "options",
    "unit_of_measurement",
    "state_class",
    "entity_picture",
    "assumed_state",
    "supported_features",
    "endpoint",
}

# Attribute keys holding datetimes (also inside lists of dicts); restored from ISO strings
_TIME_KEYS = {"time", "issue_time", "origin_time", "arrival_time", "message_time", "started_at", "updated_at"}


def _revive_times(value: Any, key: str | None = None) -> Any:
    """前回の属性で文字列になった日時を datetime に戻す（入れ子の dict・list も）。"""
    if isinstance(value, dict):
        return {k: _revive_times(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_revive_times(v, key) for v in value]
    if key in _TIME_KEYS and isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        return parsed if parsed is not None else value
    return value


# Keys of parsed dicts that are not exposed as attributes
_HIDDEN_KEYS = {"id", "summary", "scale_source"}


def attrs_from(parsed: dict) -> dict[str, Any]:
    """解釈済みの dict から属性を作る（毎回作り直す）。"""
    return {k: v for k, v in parsed.items() if k not in _HIDDEN_KEYS}


class P2PQuakeEntity(RestoreEntity):
    """デバイス情報・復元・購読をまとめた基底。"""

    _attr_has_entity_name = True
    _attr_should_poll = False

    kind: str | None = None
    restore: bool = True

    def __init__(self, entry, platform: str, unique_id: str) -> None:
        self._entry = entry
        self._attr_unique_id = unique_id
        self.entity_id = f"{platform}.{unique_id}"
        self._attr_translation_key = unique_id.removeprefix("p2p_")
        self._attr_device_info = DEVICE_INFO
        self._attr_extra_state_attributes = {}
        self._endpoint = "sandbox" if entry.options.get(CONF_SANDBOX) else "production"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # endpoint marks which feed the state came from; restore checks it
        return {**self._attr_extra_state_attributes, "endpoint": self._endpoint}

    @property
    def hub(self):
        return self._entry.runtime_data.hub

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.restore:
            last = await self.async_get_last_state()
            # Only restore states from the same feed (production vs sandbox).
            # v0.5 states have no endpoint attribute and are not restored either.
            if (
                last is not None
                and last.state not in ("unknown", "unavailable")
                and last.attributes.get("endpoint") == self._endpoint
            ):
                self._restore(last)
        if self.kind is not None:
            latest = self.hub.latest.get(self.kind)
            if latest is not None:
                self._apply(latest, True)
            self.async_on_remove(
                async_dispatcher_connect(
                    self.hass, SIGNAL_UPDATE.format(self._entry.entry_id), self._on_update
                )
            )

    @callback
    def _on_update(self, kind: str, parsed: dict, backfill: bool) -> None:
        if kind != self.kind:
            return
        self._apply(parsed, backfill)
        self.async_write_ha_state()

    @staticmethod
    def restored_attrs(last: State) -> dict[str, Any]:
        return {k: _revive_times(v, k) for k, v in last.attributes.items() if k not in _HA_ATTRS}

    def _restore(self, last: State) -> None:
        """前回の状態と属性を戻す（サブクラスで状態の型に合わせる）。"""
        raise NotImplementedError

    @callback
    def _apply(self, parsed: dict, backfill: bool) -> None:
        raise NotImplementedError
