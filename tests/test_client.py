"""client.py の試験。aiohttp の試験用サーバーで /ws と /history を立てる。"""

import asyncio
import contextlib
import json

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.p2pquake.client import P2PQuakeClient

# Local aiohttp test server on 127.0.0.1 only
pytestmark = pytest.mark.usefixtures("socket_enabled")


def msg(id_, t="2026/12/09 10:00:00.000", code=561):
    return {"id": id_, "code": code, "time": t, "area": 250}


class FakeP2P:
    """接続ごとに送るフレームの台本を持つ偽サーバー。"""

    def __init__(self, scripts, history=None, history_status=200):
        self.scripts = list(scripts)  # list[list[str | dict]]; each inner list = one connection
        self.history = history or []
        self.history_status = history_status
        self.open_connections = 0
        self.connections = 0
        self.history_queries = []
        self.history_when_open = []
        self.tsunami = []
        self.tsunami_queries = []

    async def ws(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.open_connections += 1
        script = self.scripts[self.connections] if self.connections < len(self.scripts) else []
        self.connections += 1
        try:
            close_after = script and script[-1] == "CLOSE"
            for frame in [f for f in script if f != "CLOSE"]:
                await ws.send_str(frame if isinstance(frame, str) else json.dumps(frame))
            if not close_after:
                async for _ in ws:
                    pass
        finally:
            await ws.close()
            self.open_connections -= 1
        return ws

    async def jma_tsunami(self, request):
        self.tsunami_queries.append(request.query_string)
        return web.json_response(self.tsunami)

    async def hist(self, request):
        self.history_queries.append(request.query_string)
        self.history_when_open.append(self.open_connections)
        if self.history_status != 200:
            return web.Response(status=self.history_status)
        return web.json_response(self.history)


@contextlib.asynccontextmanager
async def serve(fake):
    app = web.Application()
    app.router.add_get("/ws", fake.ws)
    app.router.add_get("/history", fake.hist)
    app.router.add_get("/jma/tsunami", fake.jma_tsunami)
    server = TestServer(app)
    await server.start_server()
    try:
        yield server
    finally:
        await server.close()


sleeps = []


async def run_until(fake, *, want_messages, want_statuses=0, timeout=5):
    got, statuses = [], []
    done = asyncio.Event()

    def check():
        if len(got) >= want_messages and len(statuses) >= want_statuses:
            done.set()

    def on_message(m, backfill):
        got.append((m, backfill))
        check()

    def on_status(c):
        statuses.append(c)
        check()

    def on_backfill(msgs):
        for m in msgs:
            got.append((m, True))
        check()

    async with serve(fake) as server, aiohttp.ClientSession() as session:
        client = P2PQuakeClient(session, str(server.make_url("/ws")), str(server.make_url("/history")),
                                on_message, on_status, on_backfill)
        sleeps.clear()

        async def no_sleep(d):
            sleeps.append(d)
            await asyncio.sleep(0)

        client._sleep = no_sleep
        task = asyncio.create_task(client.run())
        try:
            await asyncio.wait_for(done.wait(), timeout)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    return got, statuses, client


async def test_dedup_and_garbage():
    fake = FakeP2P([[msg("a1"), msg("a1"), "not json", "[1, 2]", msg("a2")]])
    got, _, _ = await run_until(fake, want_messages=2)
    assert [m["id"] for m, bf in got if not bf] == ["a1", "a2"]


async def test_reconnect_after_close():
    fake = FakeP2P([["CLOSE"], [msg("b1")]])
    got, statuses, client = await run_until(fake, want_messages=1, want_statuses=3)
    assert statuses[:3] == [True, False, True] and got[0][0]["id"] == "b1"
    assert client.last_received is not None


async def test_backfill_order_and_flag():
    hist = [msg("h3", "2026/12/09 10:00:03.000"), msg("h2", "2026/12/09 10:00:02.000"),
            msg("h1", "2026/12/09 10:00:01.000")]
    fake = FakeP2P([[msg("h3", "2026/12/09 10:00:03.000"), msg("w1")]], history=hist)
    got, _, _ = await run_until(fake, want_messages=4)
    backfilled = [m["id"] for m, bf in got if bf]
    assert backfilled[:2] == ["h1", "h2"]  # oldest first
    assert [m["id"] for m, _ in got].count("h3") == 1  # live or backfill, never both
    assert "w1" in [m["id"] for m, bf in got if not bf]
    q = fake.history_queries[0]
    assert "codes=551" in q and "codes=9611" in q and "limit=100" in q


async def test_backfill_failure_still_connects():
    fake = FakeP2P([[msg("c1")]], history_status=500)
    got, statuses, _ = await run_until(fake, want_messages=1, want_statuses=1)
    assert statuses[0] is True and got == [(msg("c1"), False)]


async def test_cancel_closes_ws():
    fake = FakeP2P([[]])
    connected = asyncio.Event()
    async with serve(fake) as server, aiohttp.ClientSession() as session:
        client = P2PQuakeClient(session, str(server.make_url("/ws")), str(server.make_url("/history")),
                                lambda m, b: None, lambda c: connected.set() if c else None, lambda ms: None)
        task = asyncio.create_task(client.run())
        await asyncio.wait_for(connected.wait(), 5)
        assert client.connected is True
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        for _ in range(50):
            if fake.open_connections == 0:
                break
            await asyncio.sleep(0.02)
        assert fake.open_connections == 0 and client.connected is False


async def test_on_message_exception_does_not_stop():
    fake = FakeP2P([[msg("e1"), msg("e2")]])
    got = []
    done = asyncio.Event()

    def on_message(m, backfill):
        got.append(m["id"])
        if m["id"] == "e1":
            raise RuntimeError("boom")
        done.set()

    async with serve(fake) as server, aiohttp.ClientSession() as session:
        client = P2PQuakeClient(session, str(server.make_url("/ws")), str(server.make_url("/history")),
                                on_message, lambda c: None, lambda ms: None)
        task = asyncio.create_task(client.run())
        await asyncio.wait_for(done.wait(), 5)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    assert got == ["e1", "e2"]


def test_backoff_sequence():
    c = P2PQuakeClient(None, "ws://x", "http://x", lambda m, b: None, lambda c: None, lambda ms: None)
    assert [c._next_backoff() for _ in range(8)] == [1, 2, 4, 8, 16, 32, 60, 60]
    c._reset_backoff()
    assert c._next_backoff() == 1


async def test_backfill_after_connect():
    fake = FakeP2P([[msg("w1")]], history=[msg("h1", code=552)])
    await run_until(fake, want_messages=2)
    assert fake.history_when_open[0] == 1  # WS was already open when /history was fetched


async def test_backfill_exception_does_not_kill_loop():
    fake = FakeP2P([[msg("w1")]], history=[{"id": [], "code": 552, "time": "2026/12/09 10:00:00"}])
    got, _, _ = await run_until(fake, want_messages=1)
    assert ("w1", False) in [(m["id"], bf) for m, bf in got]


async def test_backoff_not_reset_without_frames():
    fake = FakeP2P([["CLOSE"], ["CLOSE"], ["CLOSE"], [msg("x1")]])
    await run_until(fake, want_messages=1)
    assert sleeps[:3] == [1, 2, 4]


async def test_seen_ids_track_only_backfill_codes():
    c = P2PQuakeClient(None, "ws://x", "http://x", lambda m, b: None, lambda c: None, lambda ms: None)
    c._handle_frame('{"id": "t1", "code": 552, "time": "2026/12/09 10:00:00"}')
    for i in range(1500):
        c._handle_frame(f'{{"id": "n{i}", "code": 561, "time": "2026/12/09 10:00:00"}}')
    assert "t1" in c._seen and "n0" not in c._seen_other


async def test_backfill_includes_latest_jma_tsunami_rate_limited():
    fake = FakeP2P([], history=[msg("h1", code=551)])
    fake.tsunami = [msg("jt1", "2026/12/09 09:00:00.000", code=552), msg("jt0", "2026/12/09 08:00:00.000", code=552)]
    batches = []
    clock = [1000.0]
    async with serve(fake) as server, aiohttp.ClientSession() as session:
        client = P2PQuakeClient(session, "ws://unused", str(server.make_url("/history")),
                                lambda m, b: None, lambda c: None, batches.append,
                                tsunami_url=str(server.make_url("/jma/tsunami")))
        client._monotonic = lambda: clock[0]
        await client.backfill()
        clock[0] += 30
        await client.backfill()
        clock[0] += 31
        fake.tsunami = [msg("jt2", "2026/12/09 10:00:00.000", code=552)]
        await client.backfill()
    assert sorted(m["id"] for m in batches[0]) == ["h1", "jt1"]  # only the latest forecast
    assert fake.tsunami_queries == ["limit=1", "limit=1"]  # not again within 60 s
    assert [m["id"] for m in batches[-1]] == ["jt2"]
