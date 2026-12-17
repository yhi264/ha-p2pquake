"""電文の振り分け・HA イベント・最新の状態・ディスパッチ。"""

from __future__ import annotations

import logging
from collections.abc import Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import EVENT_MESSAGE, LAST_RECEIVED_MIN_INTERVAL, SIGNAL_GEO, SIGNAL_STATUS, SIGNAL_UPDATE
from .parse import (
    parse_eew,
    parse_eew_detection,
    parse_quake,
    parse_time,
    parse_tsunami,
    parse_userquake_evaluation,
)

_LOGGER = logging.getLogger(__name__)


class P2PQuakeHub:
    """受けた電文をイベントにし、解釈してエンティティに配る。"""

    def __init__(self, hass: HomeAssistant, entry_id: str, area_names: dict[int, str]) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.latest: dict[str, dict] = {}
        self._latest_time: dict[str, object] = {}
        self.connected = False
        self.last_received = None
        self._status_sent_at = None
        self._parsers: dict[int, tuple[str, Callable[[dict], dict]]] = {
            551: ("quake", parse_quake),
            552: ("tsunami", parse_tsunami),
            554: ("eew_detection", parse_eew_detection),
            556: ("eew", parse_eew),
            9611: ("userquake", lambda m: parse_userquake_evaluation(m, area_names)),
        }

    @callback
    def handle(self, msg: dict, backfill: bool = False) -> None:
        """WebSocket で受けた 1 通を処理する。backfill=True は handle_backfill に回す。"""
        if backfill:
            self.handle_backfill([msg])
            return
        self._touch_received()
        self.hass.bus.async_fire(EVENT_MESSAGE, msg)
        parsed = self._parse(msg)
        if parsed is None:
            return
        kind, data = parsed
        self._set_latest(kind, data)
        self._send(kind, data, False)

    @callback
    def handle_backfill(self, msgs: list[dict]) -> None:
        """取り直しの電文をまとめて処理する。

        イベントは流さない。地図には全件を古い順に渡す。エンティティには種類ごとに
        最も新しい 1 通だけを、手元の最新より新しいときだけ渡す（古い状態に戻さない・
        過去の並びをたどり直さない）。
        """
        newest: dict[str, dict] = {}
        for msg in sorted(msgs, key=lambda m: str(m.get("time", ""))):
            parsed = self._parse(msg)
            if parsed is None:
                continue
            kind, data = parsed
            async_dispatcher_send(self.hass, SIGNAL_GEO.format(self.entry_id), kind, data, True)
            newest[kind] = data
        for kind, data in newest.items():
            known = self._latest_time.get(kind)
            t = data.get("message_time")
            if known is not None and (t is None or t <= known):
                continue
            self._set_latest(kind, data)
            async_dispatcher_send(self.hass, SIGNAL_UPDATE.format(self.entry_id), kind, data, True)

    def _parse(self, msg: dict) -> tuple[str, dict] | None:
        code = msg.get("code")
        if code == 556 and msg.get("test"):
            return None
        entry = self._parsers.get(code)
        if entry is None:
            return None
        kind, parser = entry
        try:
            data = parser(msg)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to parse message id=%s code=%s", msg.get("id"), code)
            return None
        data["message_time"] = parse_time(msg.get("time"))
        return kind, data

    def _set_latest(self, kind: str, data: dict) -> None:
        self.latest[kind] = data
        t = data.get("message_time")
        known = self._latest_time.get(kind)
        if t is not None and (known is None or t > known):
            self._latest_time[kind] = t

    def _send(self, kind: str, data: dict, backfill: bool) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATE.format(self.entry_id), kind, data, backfill)
        async_dispatcher_send(self.hass, SIGNAL_GEO.format(self.entry_id), kind, data, backfill)

    def _touch_received(self) -> None:
        """受信の時刻を更新し、接続状態のセンサーへは 60 秒に 1 回まで配る（記録を増やしすぎない）。"""
        now = dt_util.utcnow()
        self.last_received = now
        sent = self._status_sent_at
        if sent is None or (now - sent).total_seconds() >= LAST_RECEIVED_MIN_INTERVAL:
            self._status_sent_at = now
            async_dispatcher_send(self.hass, SIGNAL_STATUS.format(self.entry_id), self.connected, now)

    @callback
    def set_status(self, connected: bool, last_received=None) -> None:
        """接続状態の変化を配る。"""
        self.connected = connected
        self._status_sent_at = dt_util.utcnow()
        if last_received is not None:
            self.last_received = last_received
        async_dispatcher_send(
            self.hass, SIGNAL_STATUS.format(self.entry_id), connected, self.last_received
        )
