"""見る場所ごとの判定（緊急地震速報の対象・予想震度・震源・出来事）。

Hub の SIGNAL_UPDATE を受け、場所ごとの SIGNAL_PLACE で配る:
  ("state",)                       状態が変わった
  ("event", event_type, attrs)     出来事（eew / eew_cancel / quake）。生の電文だけ
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .const import DATA_QUAKE_KEYS, EEW_ACTIVE_SECONDS, QUAKE_KEYS_MAX, SCALE_KEYS, SIGNAL_PLACE, SIGNAL_UPDATE


def _norm_pref(name: str | None) -> str:
    return (name or "").replace("(", "").replace(")", "")


def match_areas(eew: dict, areas: set[str], prefs: set[str]) -> list[dict]:
    """緊急地震速報の対象地域のうち、選んだ細分区域か府県予報区に入るもの。"""
    norm_prefs = {_norm_pref(p) for p in prefs}
    return [
        a
        for a in eew.get("areas") or []
        if a.get("name") in areas or _norm_pref(a.get("pref")) in norm_prefs
    ]


def _scale_key(code: int | None) -> str:
    return SCALE_KEYS.get(code, "unknown") if code is not None else "unknown"


class PlaceTracker:
    """1 つの見る場所の状態。"""

    def __init__(self, hass: HomeAssistant, entry_id: str, subentry_id: str, areas: set[str], prefs: set[str]) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.subentry_id = subentry_id
        self.areas = set(areas)
        self.prefs = set(prefs)
        self._signal = SIGNAL_PLACE.format(entry_id, subentry_id)
        # event_id -> (target dict, cancel timer); insertion order = newest last
        self._active: OrderedDict[str, tuple[dict, Callable[[], None]]] = OrderedDict()
        self.hypocenter: dict | None = None
        self._last_quake: dict | None = None
        # Kept in hass.data so a reload of the entry does not reset "first"
        self._quake_keys: OrderedDict[str, None] = hass.data.setdefault(DATA_QUAKE_KEYS, {}).setdefault(
            subentry_id, OrderedDict()
        )
        self._unsub: Callable[[], None] | None = None

    @callback
    def async_start(self) -> None:
        """Hub の更新を購読する。"""
        self._unsub = async_dispatcher_connect(self.hass, SIGNAL_UPDATE.format(self.entry_id), self.handle)

    @callback
    def async_shutdown(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        for _, cancel in self._active.values():
            cancel()
        self._active.clear()

    # --- state -------------------------------------------------------------

    @property
    def has_areas(self) -> bool:
        return bool(self.areas or self.prefs)

    @property
    def target_on(self) -> bool:
        return bool(self._active)

    @property
    def target(self) -> dict | None:
        """対象中の報のうち予想震度（下限）が最大のもの。同じなら新しい方。"""
        best: dict | None = None
        for t, _ in reversed(self._active.values()):
            if best is None or (t["scale_from"] if t["scale_from"] is not None else -2) > (
                best["scale_from"] if best["scale_from"] is not None else -2
            ):
                best = t
        return best

    @property
    def predicted_key(self) -> str:
        t = self.target
        if t is None:
            return "none"
        return _scale_key(t["scale_from"])

    @callback
    def restore_hypocenter(self, record: dict) -> None:
        """復元した震源を入れる（今のものより新しいときだけ）。"""
        if self._newer(record):
            self.hypocenter = record
        if record.get("source") == "quake" and (self._last_quake is None or self._is_newer(record, self._last_quake)):
            self._last_quake = record

    # --- input -------------------------------------------------------------

    @callback
    def handle(self, kind: str, data: dict, backfill: bool) -> None:
        if kind == "eew":
            self._handle_eew(data, backfill)
        elif kind == "quake":
            self._handle_quake(data, backfill)

    def _handle_eew(self, data: dict, backfill: bool) -> None:
        event_id = data.get("event_id") or data.get("id")
        if data.get("cancelled"):
            if backfill:
                return
            self._drop(event_id)
            if self.hypocenter is not None and self.hypocenter.get("source") == "eew" and self.hypocenter.get("event_id") == event_id:
                self.hypocenter = self._last_quake
            self._send_state()
            self._fire("eew_cancel", {"event_id": event_id})
            return
        record = self._eew_hypocenter(data, event_id)
        if record is not None and self._newer(record):
            self.hypocenter = record
        if backfill:
            self._send_state()
            return
        matched = match_areas(data, self.areas, self.prefs)
        if matched:
            self._activate(event_id, data, matched)
        else:
            self._drop(event_id)
        self._send_state()
        target = self._target_dict(event_id, data, matched) if matched else {}
        self._fire(
            "eew",
            {
                "in_target": bool(matched),
                "scale_from": target.get("scale_from"),
                "scale_to": target.get("scale_to"),
                "arrival_time": target.get("arrival_time"),
                "hypocenter": data.get("hypocenter"),
                "magnitude": data.get("magnitude"),
                "latitude": None if data.get("assumed_hypocenter") else data.get("latitude"),
                "longitude": None if data.get("assumed_hypocenter") else data.get("longitude"),
                "event_id": event_id,
                "serial": data.get("serial"),
            },
        )

    def _handle_quake(self, data: dict, backfill: bool) -> None:
        if data.get("latitude") is None or data.get("longitude") is None:
            return
        origin = data.get("origin_time")
        event_id = f"quake:{origin.isoformat() if origin else data.get('id')}"
        record = {
            "source": "quake",
            "latitude": data["latitude"],
            "longitude": data["longitude"],
            "hypocenter": data.get("hypocenter"),
            "magnitude": data.get("magnitude"),
            "max_scale": data.get("max_scale"),
            "time": data.get("message_time"),
            "event_id": event_id,
        }
        if self._last_quake is None or self._is_newer(record, self._last_quake):
            self._last_quake = record
        if self._newer(record):
            self.hypocenter = record
        self._send_state()
        if backfill:
            return
        key = f"{event_id}|{data.get('hypocenter')}"
        first = key not in self._quake_keys
        self._quake_keys[key] = None
        while len(self._quake_keys) > QUAKE_KEYS_MAX:
            self._quake_keys.popitem(last=False)
        self._fire(
            "quake",
            {
                "issue_type": data.get("issue_type"),
                "first": first,
                "hypocenter": data.get("hypocenter"),
                "magnitude": data.get("magnitude"),
                "max_scale": data.get("max_scale"),
                "latitude": data["latitude"],
                "longitude": data["longitude"],
                "event_id": event_id,
            },
        )

    # --- helpers -----------------------------------------------------------

    @staticmethod
    def _eew_hypocenter(data: dict, event_id: str) -> dict | None:
        if data.get("assumed_hypocenter") or data.get("latitude") is None or data.get("longitude") is None:
            return None
        return {
            "source": "eew",
            "latitude": data["latitude"],
            "longitude": data["longitude"],
            "hypocenter": data.get("hypocenter"),
            "magnitude": data.get("magnitude"),
            "max_scale": None,
            "time": data.get("message_time"),
            "event_id": event_id,
        }

    @staticmethod
    def _is_newer(a: dict, b: dict) -> bool:
        ta, tb = a.get("time"), b.get("time")
        if ta is None:
            return False
        return tb is None or ta > tb

    def _newer(self, record: dict) -> bool:
        return self.hypocenter is None or self._is_newer(record, self.hypocenter)

    @staticmethod
    def _target_dict(event_id: str, data: dict, matched: list[dict]) -> dict:
        froms = [a["scale_from"] for a in matched if a.get("scale_from") is not None and a["scale_from"] >= 0]
        tos = [a["scale_to"] for a in matched if a.get("scale_to") is not None and a["scale_to"] >= 0]
        arrivals = [a["arrival_time"] for a in matched if a.get("arrival_time") is not None]
        best = max(matched, key=lambda a: a.get("scale_from") if a.get("scale_from") is not None else -2)
        return {
            "event_id": event_id,
            "matched": [a.get("name") for a in matched],
            "arrival_time": min(arrivals) if arrivals else None,
            "scale_from": max(froms) if froms else None,
            "scale_to": max(tos) if tos else None,
            "kind_code": best.get("kind_code"),
        }

    def _activate(self, event_id: str, data: dict, matched: list[dict]) -> None:
        if event_id in self._active:
            self._active.pop(event_id)[1]()

        @callback
        def _expire(_now: Any, eid: str = event_id) -> None:
            if self._active.pop(eid, None) is not None:
                self._send_state()

        cancel = async_call_later(self.hass, EEW_ACTIVE_SECONDS, _expire)
        self._active[event_id] = (self._target_dict(event_id, data, matched), cancel)

    def _drop(self, event_id: str) -> None:
        entry = self._active.pop(event_id, None)
        if entry is not None:
            entry[1]()

    def _send_state(self) -> None:
        async_dispatcher_send(self.hass, self._signal, "state")

    def _fire(self, event_type: str, attrs: dict) -> None:
        async_dispatcher_send(self.hass, self._signal, "event", event_type, attrs)
