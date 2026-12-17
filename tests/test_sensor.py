from homeassistant.core import State
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, mock_restore_cache

from conftest import load_fixture
from fixtures.synth import eew_test
from test_parse_tsunami import seq_2025_12_08

from custom_components.p2pquake.const import DOMAIN

OLD = ("p2p_earthquake_jp", "p2p_tsunami_jp", "p2p_eew_jp", "p2p_connection_status_sensor")


async def _setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entity_ids_preserved(hass, fake_client):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    for uid in OLD:
        reg.async_get_or_create("sensor", DOMAIN, uid, suggested_object_id=uid, config_entry=entry)
    await _setup(hass, entry)
    for uid in OLD:
        assert hass.states.get(f"sensor.{uid}") is not None, uid
    for eid in ("sensor.p2p_eew_detection", "sensor.p2p_userquake_evaluation"):
        assert hass.states.get(eid) is not None, eid
    assert hass.states.get("sensor.p2p_tsunami_jp").attributes["friendly_name"] == "P2P地震情報 Tsunami forecast"


async def test_tsunami_real_sequence(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    states = []
    for m in seq_2025_12_08():
        hub.handle(m, False)
        await hass.async_block_till_done()
        states.append(hass.states.get("sensor.p2p_tsunami_jp").state)
    assert states == ["watch", "warning", "watch", "none"]
    s = hass.states.get("sensor.p2p_tsunami_jp")
    assert s.attributes["areas"] == [] and s.attributes["cancelled"] is True
    assert s.attributes["options"] == ["none", "undetermined", "watch", "warning", "major_warning"]


async def test_earthquake_state_and_attributes_reset(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    prod = load_fixture("prod_history_551.json")
    detail = max(prod, key=lambda m: len(m.get("points", [])))
    foreign = next(m for m in prod if m["issue"]["type"] == "Foreign")
    hub.handle(detail, False)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.p2p_earthquake_jp")
    assert s.attributes["points_total"] == 305 and len(s.attributes["points"]) == 100
    assert "summary" not in s.attributes and "id" not in s.attributes
    hub.handle(foreign, False)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.p2p_earthquake_jp")
    assert s.state.startswith("遠地 ")
    assert s.attributes["points"] == [] and s.attributes["points_total"] == 0


async def test_eew_not_overwritten_by_554_and_test_ignored(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    base = load_fixture("prod_history_556.json")[0]
    hub.handle(base, False)
    hub.handle(load_fixture("prod_history_554.json")[0], False)
    hub.handle(eew_test(base), False)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.p2p_eew_jp")
    assert s.state == "緊急地震速報（警報） 熊本県天草・芦北地方 第1報"
    assert s.attributes["prefs"] == ["熊本", "鹿児島"] and s.attributes["serial"] == 1
    d = hass.states.get("sensor.p2p_eew_detection")
    assert d.state.startswith("2026-11-18T17:22:30")  # 02:22:30 JST in UTC and d.attributes["type"] == "Full"


async def test_userquake_evaluation(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    m = next(m for m in load_fixture("prod_history_9611.json") if m["area_confidences"])
    hub.handle(m, False)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.p2p_userquake_evaluation")
    assert s.state.startswith(f'{m["count"]}件') and s.attributes["areas"]


async def test_restore_after_restart(hass, fake_client):
    mock_restore_cache(hass, [
        State("sensor.p2p_tsunami_jp", "watch", {"areas": [{"name": "岩手県"}], "friendly_name": "x",
                                                 "endpoint": "production"}),
        State("sensor.p2p_earthquake_jp", "震度3 岩手県沖 M4.0", {"magnitude": 4.0,
                                                               "endpoint": "production"}),
        State("sensor.p2p_connection_status_sensor", "connected", {}),
    ])
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    s = hass.states.get("sensor.p2p_tsunami_jp")
    assert s.state == "watch" and s.attributes["areas"][0]["name"] == "岩手県"
    assert hass.states.get("sensor.p2p_earthquake_jp").attributes["magnitude"] == 4.0
    assert hass.states.get("sensor.p2p_connection_status_sensor").state == "disconnected"


async def test_connection_status(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    hub.set_status(True)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.p2p_connection_status_sensor")
    assert s.state == "connected" and s.attributes["endpoint"] == "production"
    hub.set_status(False)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_connection_status_sensor").state == "disconnected"


async def test_v05_state_not_restored(hass, fake_client):
    mock_restore_cache(hass, [
        State("sensor.p2p_eew_jp", "緊急地震速報(検知) @ Full", {"type": "eew_detection", "detection_type": "Full"}),
        State("sensor.p2p_tsunami_jp", "津波情報", {}),
    ])
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    s = hass.states.get("sensor.p2p_eew_jp")
    assert s.state == "unknown" and "detection_type" not in s.attributes
    assert hass.states.get("sensor.p2p_tsunami_jp").state == "unknown"


async def test_last_received_updates_on_messages(hass, setup_entry, freezer):
    """受信のたびに last_received を更新する（書き込みは 60 秒に 1 回まで）。"""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    hub = setup_entry.runtime_data.hub
    hub.set_status(True, dt_util.utcnow())
    await hass.async_block_till_done()
    first = hass.states.get("sensor.p2p_connection_status_sensor").attributes["last_received"]
    msg = {"id": "x1", "code": 555, "time": "2026/12/18 00:00:00.000"}
    freezer.tick(timedelta(seconds=61))
    hub.handle(msg, False)
    await hass.async_block_till_done()
    second = hass.states.get("sensor.p2p_connection_status_sensor").attributes["last_received"]
    assert second == dt_util.utcnow() and second != first
    freezer.tick(timedelta(seconds=10))
    hub.handle({**msg, "id": "x2"}, False)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_connection_status_sensor").attributes["last_received"] == second


def test_restored_time_attributes_are_datetimes():
    """前回の属性の日時（入れ子を含む）は datetime に戻す。日時でない文字列はそのまま。"""
    from datetime import datetime

    from custom_components.p2pquake.entity import P2PQuakeEntity

    last = State("sensor.p2p_eew_jp", "x", {
        "origin_time": "2026-11-19T02:22:25+09:00",
        "areas": [{"name": "熊本県熊本", "arrival_time": "2026-11-19T02:22:28+09:00"}],
        "hypocenter": "熊本県天草・芦北地方",
        "issue_time": None,
    })
    attrs = P2PQuakeEntity.restored_attrs(last)
    assert isinstance(attrs["origin_time"], datetime)
    assert isinstance(attrs["areas"][0]["arrival_time"], datetime)
    assert attrs["hypocenter"] == "熊本県天草・芦北地方" and attrs["issue_time"] is None
