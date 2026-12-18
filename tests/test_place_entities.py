"""見る場所のエンティティ（対象・予想震度・距離・イベント）。"""

import pytest
from conftest import load_fixture
from fixtures import synth
from homeassistant.core import State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, mock_restore_cache

from custom_components.p2pquake.const import DOMAIN

KUMAMOTO_EEW = load_fixture("prod_history_556.json")[0]
QUAKES = load_fixture("prod_history_551.json")
DEST = next(m for m in QUAKES if m["earthquake"]["time"] == "2026/12/03 13:01:00" and m["issue"]["type"] == "Destination")
SUFFIXES = ("eew_target", "predicted_scale", "distance", "event")


def make_entry(hass, data=None, title="Home", options=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        title="P2P地震情報",
        options=options or {},
        subentries_data=[
            {
                "subentry_type": "place",
                "title": title,
                "data": data or {"zone": "zone.home", "areas": ["熊本県天草・芦北"], "prefs": []},
                "unique_id": None,
            }
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    (sub_id,) = entry.subentries
    return sub_id


def eid(hass, sub_id, suffix, domain):
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{sub_id}_{suffix}")


@pytest.fixture
async def setup_place(hass, fake_client):
    hass.states.async_set("zone.home", "0", {"latitude": 32.80, "longitude": 130.71, "radius": 100})
    entry = make_entry(hass)
    sub_id = await setup(hass, entry)
    return entry, sub_id


def ids(hass, sub_id):
    return {
        "target": eid(hass, sub_id, "eew_target", "binary_sensor"),
        "scale": eid(hass, sub_id, "predicted_scale", "sensor"),
        "distance": eid(hass, sub_id, "distance", "sensor"),
        "event": eid(hass, sub_id, "event", "event"),
    }


async def send(hass, entry, msg):
    entry.runtime_data.hub.handle(msg, False)
    await hass.async_block_till_done()


async def test_place_entities_created(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    assert all(e.values())
    # README の例が使う entity_id（英語・場所の名前 Home）
    assert e["scale"] == "sensor.home_predicted_intensity" and e["event"] == "event.home_earthquake"
    reg = er.async_get(hass)
    devices = {reg.async_get(v).device_id for v in e.values()}
    assert len(devices) == 1
    assert dr.async_get(hass).async_get(devices.pop()).name == "Home"
    assert hass.states.get(e["target"]).state == "off"
    assert hass.states.get(e["scale"]).state == "none"


async def test_place_device_links_to_hub_without_deprecated_via_device(hass, fake_client, caplog):
    """地点のデバイスは親（P2P地震情報）に via_device_id でつながり、非推奨の via_device を使わない（HA 2027.8 で廃止）。"""
    hass.states.async_set("zone.home", "0", {"latitude": 32.80, "longitude": 130.71, "radius": 100})
    entry = make_entry(hass)
    sub_id = await setup(hass, entry)
    devreg = dr.async_get(hass)
    hub = devreg.async_get_device_by_identifier((DOMAIN, "p2pquake_ws"), entry.entry_id)
    place = devreg.async_get_device_by_identifier((DOMAIN, sub_id), entry.entry_id)
    assert hub is not None and place is not None
    assert place.via_device_id == hub.id
    assert "deprecated `via_device`" not in caplog.text


def test_via_device_branch_for_older_home_assistant(monkeypatch):
    """via_device_id を持たない HA（2026.8 より前）では従来の via_device を渡す。"""
    from types import SimpleNamespace
    from typing import TypedDict

    from custom_components.p2pquake import place_entity

    class Old(TypedDict, total=False):  # HA 2026.1–2026.7
        via_device: tuple[str, str]

    class New(TypedDict, total=False):  # HA 2026.8–
        via_device: tuple[str, str]
        via_device_id: str

    assert not place_entity.supports_via_device_id(Old)
    assert place_entity.supports_via_device_id(New)
    assert place_entity.supports_via_device_id(dr.DeviceInfo)  # this HA (dataclass)
    entry = SimpleNamespace(runtime_data=SimpleNamespace(hub_device_id="abc"))
    monkeypatch.setattr(place_entity, "_HAS_VIA_DEVICE_ID", False)
    assert place_entity._via_hub(entry) == {"via_device": (DOMAIN, "p2pquake_ws")}
    monkeypatch.setattr(place_entity, "_HAS_VIA_DEVICE_ID", True)
    assert place_entity._via_hub(entry) == {"via_device_id": "abc"}


async def test_eew_flows_to_entities(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    await send(hass, entry, KUMAMOTO_EEW)
    assert hass.states.get(e["target"]).state == "on"
    assert hass.states.get(e["target"]).attributes["matched"] == ["熊本県天草・芦北"]
    s = hass.states.get(e["scale"])
    assert s.state == "5_lower" and s.attributes["scale_from"] == 45
    ev = hass.states.get(e["event"])
    assert ev.attributes["event_type"] == "eew" and ev.attributes["in_target"] is True


async def test_test_eew_changes_nothing(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    await send(hass, entry, synth.eew_test(KUMAMOTO_EEW))
    assert hass.states.get(e["target"]).state == "off"
    assert hass.states.get(e["event"]).state == "unknown"


async def test_distance_from_zone(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    await send(hass, entry, DEST)
    d1 = float(hass.states.get(e["distance"]).state)
    assert 0 < d1 < 200
    ev = hass.states.get(e["event"])
    assert ev.attributes["event_type"] == "quake" and ev.attributes["first"] is True
    assert ev.attributes["distance_km"] == pytest.approx(d1, abs=0.2)
    hass.states.async_set("zone.home", "0", {"latitude": 35.68, "longitude": 139.77, "radius": 100})
    await send(hass, entry, next(m for m in QUAKES if m["earthquake"]["time"] == "2026/12/03 13:01:00" and m["issue"]["type"] == "DetailScale"))
    assert float(hass.states.get(e["distance"]).state) > 600


async def test_zone_missing(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    hass.states.async_remove("zone.home")
    await send(hass, entry, DEST)
    assert hass.states.get(e["distance"]).state == "unavailable"
    assert hass.states.get(e["event"]).attributes["distance_km"] is None


async def test_place_without_areas(hass, fake_client):
    hass.states.async_set("zone.home", "0", {"latitude": 32.80, "longitude": 130.71, "radius": 100})
    entry = make_entry(hass, {"zone": "zone.home", "areas": [], "prefs": []})
    sub_id = await setup(hass, entry)
    e = ids(hass, sub_id)
    assert e["target"] is None and e["scale"] is None and e["distance"] and e["event"]
    await send(hass, entry, KUMAMOTO_EEW)
    assert hass.states.get(e["event"]).attributes["in_target"] is False


@pytest.mark.parametrize(("endpoint", "restored"), [("sandbox", False), ("production", True)])
async def test_distance_restore_same_endpoint_only(hass, fake_client, endpoint, restored):
    hass.states.async_set("zone.home", "0", {"latitude": 32.80, "longitude": 130.71, "radius": 100})
    entry = make_entry(hass)
    (sub_id,) = entry.subentries
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, f"{sub_id}_distance", suggested_object_id="home_distance", config_entry=entry,
        config_subentry_id=sub_id,
    )
    mock_restore_cache(hass, [State("sensor.home_distance", "12.3", {
        "source": "quake", "latitude": 32.5, "longitude": 130.6, "hypocenter": "熊本県熊本地方",
        "time": "2026-12-03T13:04:42.928000+09:00", "event_id": "quake:x", "endpoint": endpoint})])
    await setup(hass, entry)
    state = hass.states.get("sensor.home_distance").state
    assert (state not in ("unknown", "unavailable")) is restored


async def test_subentry_removed_entities_gone(hass, setup_place):
    entry, sub_id = setup_place
    assert hass.config_entries.async_remove_subentry(entry, sub_id)
    await hass.async_block_till_done()
    assert all(v is None for v in ids(hass, sub_id).values())


async def test_existing_entities_unchanged(hass, setup_place):
    for eid_ in ("sensor.p2p_earthquake_jp", "sensor.p2p_tsunami_jp", "binary_sensor.p2p_tsunami_active",
                 "sensor.p2p_eew_jp", "binary_sensor.p2p_eew_active", "sensor.p2p_eew_detection",
                 "sensor.p2p_userquake_evaluation", "sensor.p2p_connection_status_sensor"):
        assert hass.states.get(eid_) is not None, eid_


async def test_adding_place_creates_entities(hass, setup_entry):
    hass.states.async_set("zone.home", "0", {"latitude": 32.80, "longitude": 130.71, "radius": 100})
    r = await hass.config_entries.subentries.async_init((setup_entry.entry_id, "place"), context={"source": "user"})
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": "Home", "zone": "zone.home"})
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"next_step_id": "area_manual"})
    await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": [], "prefs": ["熊本"]})
    await hass.async_block_till_done()
    (sub_id,) = setup_entry.subentries
    e = ids(hass, sub_id)
    assert all(e.values())
    await send(hass, setup_entry, KUMAMOTO_EEW)
    assert hass.states.get(e["target"]).state == "on"


async def test_reconfigure_to_no_areas_removes_target_entities(hass, setup_place):
    entry, sub_id = setup_place
    assert ids(hass, sub_id)["target"] and ids(hass, sub_id)["scale"]
    r = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "place"), context={"source": "reconfigure", "subentry_id": sub_id}
    )
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": "Home", "zone": "zone.home"})
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"next_step_id": "area_manual"})
    await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": [], "prefs": []})
    await hass.async_block_till_done()
    e = ids(hass, sub_id)
    assert e["target"] is None and e["scale"] is None
    assert e["distance"] and e["event"]


async def test_m1_zone_removed_makes_distance_unavailable_now(hass, setup_place):
    entry, sub_id = setup_place
    e = ids(hass, sub_id)
    await send(hass, entry, DEST)
    assert hass.states.get(e["distance"]).state not in ("unknown", "unavailable")
    hass.states.async_remove("zone.home")
    await hass.async_block_till_done()
    assert hass.states.get(e["distance"]).state == "unavailable"
