"""P2P地震情報 の WebSocket 受信・再接続・重複除去・起動時の取り直し。"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timezone

import aiohttp

from .const import BACKFILL_CODES, SEEN_IDS_MAX, TSUNAMI_FETCH_MIN_INTERVAL

_LOGGER = logging.getLogger(__name__)

BACKOFF_INITIAL = 1
BACKOFF_MAX = 60
HEARTBEAT = 30
HISTORY_TIMEOUT = 15
SEEN_OTHER_MAX = 200


class P2PQuakeClient:
    """WebSocket を 1 本保ち、電文を on_message(msg, backfill) に渡す。"""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        ws_url: str,
        history_url: str,
        on_message: Callable[[dict, bool], None],
        on_status: Callable[[bool], None],
        on_backfill: Callable[[list[dict]], None],
        tsunami_url: str | None = None,
    ) -> None:
        self._session = session
        self._ws_url = ws_url
        self._history_url = history_url
        self._on_message = on_message
        self._on_status = on_status
        self._on_backfill = on_backfill
        self._tsunami_url = tsunami_url
        self._last_tsunami_fetch: float | None = None
        self._monotonic = time.monotonic
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._seen_other: OrderedDict[str, None] = OrderedDict()
        self._backoff = BACKOFF_INITIAL
        self._sleep = asyncio.sleep
        self.connected = False
        self.last_received: datetime | None = None

    # --- backoff ---
    def _next_backoff(self) -> int:
        value = self._backoff
        self._backoff = min(self._backoff * 2, BACKOFF_MAX)
        return value

    def _reset_backoff(self) -> None:
        self._backoff = BACKOFF_INITIAL

    # --- dedup ---
    def _is_new(self, msg: dict) -> bool:
        """未見の id なら True。取り直しの対象の code だけを記憶する（555・561 で溢れさせない）。"""
        msg_id = msg.get("id")
        if not isinstance(msg_id, str):
            return True
        if msg.get("code") in BACKFILL_CODES:
            seen, limit = self._seen, SEEN_IDS_MAX
        else:
            seen, limit = self._seen_other, SEEN_OTHER_MAX
        if msg_id in seen:
            return False
        seen[msg_id] = None
        while len(seen) > limit:
            seen.popitem(last=False)
        return True

    def _dispatch(self, msg: dict, backfill: bool) -> None:
        try:
            self._on_message(msg, backfill)
        except Exception:  # noqa: BLE001 - never let a handler stop the receive loop
            _LOGGER.exception("Error while handling message id=%s code=%s", msg.get("id"), msg.get("code"))

    def _set_status(self, connected: bool) -> None:
        if self.connected == connected:
            return
        self.connected = connected
        try:
            self._on_status(connected)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Error in status callback")

    async def backfill(self) -> None:
        """/history から直近を取り、未見のものを古い順にまとめて on_backfill に渡す。失敗は握る。"""
        params = [("codes", str(c)) for c in BACKFILL_CODES] + [("limit", "100")]
        items = await self._get_list(self._history_url, params)
        # /history may not reach back to the latest tsunami forecast (or its
        # cancellation); the JMA tsunami list always has it as the first item.
        now = self._monotonic()
        if self._tsunami_url and (
            self._last_tsunami_fetch is None or now - self._last_tsunami_fetch >= TSUNAMI_FETCH_MIN_INTERVAL
        ):
            self._last_tsunami_fetch = now
            items += (await self._get_list(self._tsunami_url, [("limit", "1")]))[:1]
        items.sort(key=lambda m: str(m.get("time", "")))
        fresh = [m for m in items if self._is_new(m)]
        if not fresh:
            return
        try:
            self._on_backfill(fresh)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Error while handling backfill of %d messages", len(fresh))

    async def _get_list(self, url: str, params: list[tuple[str, str]]) -> list[dict]:
        """GET して dict の list を返す。失敗は警告ログで空にする。"""
        try:
            async with self._session.get(
                url, params=params, timeout=aiohttp.ClientTimeout(total=HISTORY_TIMEOUT)
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Backfill from %s failed: %s", url, err)
            return []
        if not isinstance(data, list):
            _LOGGER.warning("Unexpected response type from %s: %s", url, type(data).__name__)
            return []
        return [m for m in data if isinstance(m, dict)]

    def _handle_frame(self, text: str) -> None:
        try:
            msg = json.loads(text)
        except ValueError:
            _LOGGER.debug("Ignoring non-JSON frame: %.100s", text)
            return
        if not isinstance(msg, dict):
            _LOGGER.debug("Ignoring non-object frame: %.100s", text)
            return
        self.last_received = datetime.now(timezone.utc)
        self._reset_backoff()
        if self._is_new(msg):
            self._dispatch(msg, False)

    async def run(self) -> None:
        """切断されても再接続し続ける。cancel で接続を閉じて抜ける。"""
        try:
            while True:
                backfill_task: asyncio.Task | None = None
                try:
                    async with self._session.ws_connect(self._ws_url, heartbeat=HEARTBEAT) as ws:
                        self._set_status(True)
                        # Backfill after connecting so nothing falls into the gap.
                        # It runs alongside the receive loop; the hub drops
                        # backfilled messages older than what it already has.
                        backfill_task = asyncio.create_task(self.backfill())
                        async for frame in ws:
                            if frame.type == aiohttp.WSMsgType.TEXT:
                                self._handle_frame(frame.data)
                            elif frame.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
                        _LOGGER.info("WebSocket closed (code=%s)", ws.close_code)
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("WebSocket error: %s", err)
                finally:
                    if backfill_task is not None and not backfill_task.done():
                        backfill_task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await backfill_task
                self._set_status(False)
                delay = self._next_backoff()
                _LOGGER.debug("Reconnecting in %s s", delay)
                await self._sleep(delay)
        finally:
            self._set_status(False)
