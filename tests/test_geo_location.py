from datetime import timedelta

from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from conftest import load_fixture
from fixtures.synth import eew_cancel, eew_followup


def geo_states(hass):
    return [s for s in hass.states.async_all("geo_location") if s.attributes.get("source") == "p2pquake"]


async def tick(hass, freezer, td):
    freezer.tick(td)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def triplet():
    msgs = load_fixture("prod_history_551.json")
    same = sorted((m for m in msgs if m["earthquake"]["time"] == "2026/12/03 13:01:00"), key=lambda m: m["time"])
    order = {"ScalePrompt": 0, "Destination": 1, "DetailScale": 2}
    return sorted(same, key=lambda m: order[m["issue"]["type"]])


async def test_quake_points_merge(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    sp, dest, detail = triplet()
    hub.handle(sp, False)
    await hass.async_block_till_done()
    assert geo_states(hass) == []
    hub.handle(dest, False)
    await hass.async_block_till_done()
    assert len(geo_states(hass)) == 1
    hub.handle(detail, False)
    await hass.async_block_till_done()
    (s,) = geo_states(hass)
    h = detail["earthquake"]["hypocenter"]
    assert s.attributes["latitude"] == h["latitude"] and s.attributes["longitude"] == h["longitude"]
    assert s.attributes["kind"] == "quake" and s.attributes["max_scale_text"]
    assert s.attributes["friendly_name"].startswith(f'M{h["magnitude"]:.1f} 熊本県熊本地方')


async def test_eew_point_update_and_cancel(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    base = load_fixture("prod_history_556.json")[0]
    hub.handle(base, False)
    hub.handle(eew_followup(base, 2, []), False)
    await hass.async_block_till_done()
    (s,) = geo_states(hass)
    assert s.attributes["kind"] == "eew" and s.attributes["serial"] == 2
    assert s.attributes["friendly_name"] == "EEW 熊本県天草・芦北地方 仮定震源"
    hub.handle(eew_cancel(base), False)
    await hass.async_block_till_done()
    assert geo_states(hass) == []


async def test_expiry_uses_receive_time_for_live(hass, setup_entry, freezer):
    hub = setup_entry.runtime_data.hub
    hub.handle(load_fixture("sandbox_history_556.json")[0], False)  # a 2023 message, received now
    await hass.async_block_till_done()
    assert len(geo_states(hass)) == 1
    await tick(hass, freezer, timedelta(hours=23, minutes=59))
    assert len(geo_states(hass)) == 1
    await tick(hass, freezer, timedelta(minutes=2))
    assert geo_states(hass) == []


async def test_backfill_old_message_not_shown(hass, setup_entry, freezer):
    freezer.move_to("2026-12-09T12:00:00+09:00")
    # prod 556 has time 2026/11/19 (sandbox "time" is the re-delivery time, not 2023)
    setup_entry.runtime_data.hub.handle(load_fixture("prod_history_556.json")[0], True)
    await tick(hass, freezer, timedelta(minutes=1))
    assert geo_states(hass) == []


async def test_backfill_recent_message_shown(hass, setup_entry, freezer):
    m = load_fixture("prod_history_556.json")[0]
    freezer.move_to("2026-11-19T03:00:00+09:00")
    setup_entry.runtime_data.hub.handle(m, True)
    await hass.async_block_till_done()
    assert len(geo_states(hass)) == 1


async def test_distance_from_home(hass, setup_entry):
    hass.config.latitude, hass.config.longitude = 32.80, 130.71  # a point near the hypocenter of the sample EEW
    setup_entry.runtime_data.hub.handle(load_fixture("prod_history_556.json")[0], False)
    await hass.async_block_till_done()
    (s,) = geo_states(hass)
    assert 0 < float(s.state) < 200 and s.attributes["unit_of_measurement"] == "km"


async def test_backfill_batch_reaches_map(hass, setup_entry, freezer):
    freezer.move_to("2026-12-03T14:00:00+09:00")
    setup_entry.runtime_data.hub.handle_backfill(triplet())
    await hass.async_block_till_done()
    assert len(geo_states(hass)) == 1
