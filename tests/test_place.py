"""見る場所の判定器 PlaceTracker。"""

from datetime import timedelta

import pytest
from conftest import load_fixture
from fixtures import synth
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.p2pquake.const import SIGNAL_PLACE
from custom_components.p2pquake.parse import parse_eew, parse_quake, parse_time
from custom_components.p2pquake.place import PlaceTracker, match_areas

KUMAMOTO_EEW = load_fixture("prod_history_556.json")[0]  # 熊本県天草・芦北 45, 鹿児島県薩摩 45, 熊本県熊本 40, 熊本県球磨 40
QUAKES = load_fixture("prod_history_551.json")


def eew(msg):
    d = parse_eew(msg)
    d["message_time"] = parse_time(msg["time"])
    return d


def quake(msg):
    d = parse_quake(msg)
    d["message_time"] = parse_time(msg["time"])
    return d


def quake_pair():
    """同じ地震の Destination と DetailScale（2026-12-03 13:01）。"""
    same = [m for m in QUAKES if m["earthquake"]["time"] == "2026/12/03 13:01:00"]
    dest = next(m for m in same if m["issue"]["type"] == "Destination")
    detail = next(m for m in same if m["issue"]["type"] == "DetailScale")
    return dest, detail


@pytest.fixture
def tracker(hass):
    t = PlaceTracker(hass, "entry1", "sub1", {"熊本県天草・芦北"}, set())
    events: list[tuple] = []
    states: list[str] = []

    def on_signal(what, *args):
        if what == "event":
            events.append(args)
        else:
            states.append(what)

    async_dispatcher_connect(hass, SIGNAL_PLACE.format("entry1", "sub1"), on_signal)
    t.events = events
    t.states = states
    yield t
    t.async_shutdown()


async def tick(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def test_match_by_area_and_pref():
    e = eew(KUMAMOTO_EEW)
    assert [a["name"] for a in match_areas(e, {"熊本県天草・芦北"}, set())] == ["熊本県天草・芦北"]
    assert {a["pref"] for a in match_areas(e, set(), {"鹿児島"})} == {"鹿児島"}
    assert match_areas(e, {"東京都２３区"}, {"東京"}) == []


def test_match_pref_ignores_parentheses():
    e = {"areas": [{"pref": "奄美群島", "name": "鹿児島県奄美北部"}]}
    assert len(match_areas(e, set(), {"奄美(群島)"})) == 1


async def test_target_on_then_expires(hass, tracker, freezer):
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)
    await hass.async_block_till_done()
    assert tracker.target_on and tracker.predicted_key == "5_lower"
    assert tracker.target["matched"] == ["熊本県天草・芦北"] and tracker.target["scale_from"] == 45
    await tick(hass, freezer, 181)
    assert not tracker.target_on and tracker.predicted_key == "none" and tracker.target is None


async def test_eew_event_fired_even_outside_target(hass, tracker):
    t2 = PlaceTracker(hass, "entry1", "sub2", {"東京都２３区"}, set())
    got = []
    async_dispatcher_connect(hass, SIGNAL_PLACE.format("entry1", "sub2"), lambda w, *a: w == "event" and got.append(a))
    t2.handle("eew", eew(KUMAMOTO_EEW), False)
    await hass.async_block_till_done()
    (event_type, attrs), = got
    assert event_type == "eew" and attrs["in_target"] is False and attrs["event_id"] == "20261119022225"
    assert not t2.target_on
    t2.async_shutdown()


async def test_followup_drops_area(hass, tracker):
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)
    f = synth.eew_followup(KUMAMOTO_EEW, 2, [])
    f["areas"] = [a for a in f["areas"] if a["name"] != "熊本県天草・芦北"]
    tracker.handle("eew", eew(f), False)
    await hass.async_block_till_done()
    assert not tracker.target_on and tracker.predicted_key == "none"


async def test_cancel_turns_off_and_fires(hass, tracker):
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)
    tracker.handle("eew", eew(synth.eew_cancel(KUMAMOTO_EEW)), False)
    await hass.async_block_till_done()
    assert not tracker.target_on
    assert [e[0] for e in tracker.events] == ["eew", "eew_cancel"]
    assert tracker.events[1][1]["event_id"] == "20261119022225"


async def test_backfill_does_nothing(hass, tracker):
    tracker.handle("eew", eew(KUMAMOTO_EEW), True)
    tracker.handle("quake", quake(quake_pair()[0]), True)
    await hass.async_block_till_done()
    assert not tracker.target_on and tracker.events == []
    assert tracker.hypocenter["source"] == "quake"  # backfill still updates the hypocenter


async def test_two_events_overlap(hass, tracker, freezer):
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)
    await tick(hass, freezer, 100)
    other = synth.eew_followup(KUMAMOTO_EEW, 1, [])
    other["issue"]["eventId"] = "20261119022399"
    other["areas"][0]["scaleFrom"] = 50
    tracker.handle("eew", eew(other), False)
    await tick(hass, freezer, 100)  # first expired at 180
    assert tracker.target_on and tracker.target["event_id"] == "20261119022399"
    assert tracker.predicted_key == "5_upper"
    await tick(hass, freezer, 100)
    assert not tracker.target_on


async def test_assumed_hypocenter_keeps_distance(hass, tracker):
    tracker.handle("quake", quake(quake_pair()[0]), False)
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)  # 仮定震源要素
    await hass.async_block_till_done()
    assert tracker.hypocenter["source"] == "quake"


async def test_quake_first_flag(hass, tracker):
    dest, detail = quake_pair()
    tracker.handle("quake", quake(dest), False)
    tracker.handle("quake", quake(detail), False)
    await hass.async_block_till_done()
    firsts = [(e[1]["issue_type"], e[1]["first"]) for e in tracker.events if e[0] == "quake"]
    assert firsts == [("Destination", True), ("DetailScale", False)]
    assert tracker.events[0][1]["event_id"].startswith("quake:2026-12-03T13:01:00")


async def test_hypocenter_newer_only_and_cancel_revert(hass, tracker):
    dest, detail = quake_pair()
    tracker.handle("quake", quake(detail), False)
    tracker.handle("quake", quake(dest), True)  # older, backfill → no change
    assert tracker.hypocenter["time"] == parse_time(detail["time"])
    real = load_fixture("sandbox_history_556.json")[0]  # real hypocenter (not assumed)
    real = synth.eew_followup(real, 1, [])
    real["time"] = "2026/12/09 00:00:00.000"
    tracker.handle("eew", eew(real), False)
    assert tracker.hypocenter["source"] == "eew"
    tracker.handle("eew", eew(synth.eew_cancel(real)), False)
    await hass.async_block_till_done()
    assert tracker.hypocenter["source"] == "quake" and tracker.hypocenter["time"] == parse_time(detail["time"])


async def test_m2_restored_quake_is_cancel_fallback(hass, tracker):
    """再起動後（復元した地震情報だけがある）に EEW が取り消されたら、復元した値に戻る。"""
    detail = quake_pair()[1]
    restored = {"source": "quake", "latitude": 32.5, "longitude": 130.6, "hypocenter": "熊本県熊本地方",
                "magnitude": 3.0, "max_scale": 30, "event_id": "quake:x", "time": parse_time(detail["time"])}
    tracker.restore_hypocenter(restored)
    real = synth.eew_followup(load_fixture("sandbox_history_556.json")[0], 1, [])
    real["time"] = "2026/12/09 00:00:00.000"
    tracker.handle("eew", eew(real), False)
    tracker.handle("eew", eew(synth.eew_cancel(real)), False)
    await hass.async_block_till_done()
    assert tracker.hypocenter == restored


async def test_m3_first_survives_new_tracker_for_same_place(hass, tracker):
    """読み込み直し（同じ場所の判定器を作り直す）をまたいでも、続きの電文は first False。"""
    dest, detail = quake_pair()
    tracker.handle("quake", quake(dest), False)
    again = PlaceTracker(hass, "entry1", "sub1", {"熊本県天草・芦北"}, set())
    got = []
    async_dispatcher_connect(hass, SIGNAL_PLACE.format("entry1", "sub1"), lambda w, *a: w == "event" and got.append(a))
    again.handle("quake", quake(detail), False)
    await hass.async_block_till_done()
    assert got[-1][1]["first"] is False
    again.async_shutdown()


async def test_m4_predicted_is_max_of_active(hass, tracker):
    """2 本重なったら、対象中の報のうち予想震度が最大のものを出す（続報で下がらない）。"""
    tracker.handle("eew", eew(KUMAMOTO_EEW), False)  # A: 5-
    b = synth.eew_followup(KUMAMOTO_EEW, 1, [])
    b["issue"]["eventId"] = "20261119022399"
    b["areas"][0]["scaleFrom"] = 55
    tracker.handle("eew", eew(b), False)  # B: 6-
    a2 = synth.eew_followup(KUMAMOTO_EEW, 2, [])  # A again: 5-
    tracker.handle("eew", eew(a2), False)
    await hass.async_block_till_done()
    assert tracker.predicted_key == "6_lower" and tracker.target["event_id"] == "20261119022399"
