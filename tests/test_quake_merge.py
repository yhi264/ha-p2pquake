"""全国の地震センサーは同じ地震の 551 を重ね、電文に無い値で前の値を消さない。

気象庁の震度速報（ScalePrompt）は様式に震源・M・津波の欄が無く、震源に関する情報の後にも
出し直される（2026-12-18 北海道東方沖: 震源 21:58:27 → 震度速報 21:59:22）。
"""

import copy

from conftest import load_fixture
from homeassistant.core import State
from pytest_homeassistant.common import MockConfigEntry, mock_restore_cache

from custom_components.p2pquake.const import DOMAIN
from custom_components.p2pquake.entity import attrs_from
from custom_components.p2pquake.parse import merge_quake, parse_quake

HOKKAIDO = load_fixture("prod_2026-12-18_hokkaido_551.json")
SENSOR = "sensor.p2p_earthquake_jp"


def _by_type(t, nth=0):
    return [m for m in HOKKAIDO if m["issue"]["type"] == t][nth]


async def test_real_sequence_never_goes_back(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    seen = []
    for m in HOKKAIDO:
        hub.handle(m, False)
        await hass.async_block_till_done()
        s = hass.states.get(SENSOR)
        seen.append((m["issue"]["type"], s.state, s.attributes["max_scale"], s.attributes["hypocenter"],
                     s.attributes["domestic_tsunami"], s.attributes["points_total"]))
    assert seen == [
        ("ScalePrompt", "震度5強 震源調査中", 50, None, "Checking", 6),
        ("ScalePrompt", "震度5強 震源調査中", 50, None, "Checking", 11),
        ("ScalePrompt", "震度5強 震源調査中", 50, None, "Checking", 14),
        ("ScalePrompt", "震度5強 震源調査中", 50, None, "Checking", 26),
        # Destination has no scale: keep the scale group of the prompt
        ("Destination", "震度5強 北海道東方沖 M7.2", 50, "北海道東方沖", "NonEffective", 26),
        # A later prompt has no hypocenter or tsunami field: keep them, take its wider points
        ("ScalePrompt", "震度5強 北海道東方沖 M7.2", 50, "北海道東方沖", "NonEffective", 31),
        ("DetailScale", "震度5強 北海道東方沖 M7.2", 50, "北海道東方沖", "NonEffective", 830),
    ]
    s = hass.states.get(SENSOR)
    assert s.attributes["issue_type"] == "DetailScale" and s.attributes["magnitude"] == 7.2


def test_issue_fields_come_from_the_new_message():
    dest = parse_quake(_by_type("Destination"))
    late = parse_quake(_by_type("ScalePrompt", 4))
    merged = merge_quake(dest, late)
    assert merged["issue_type"] == "ScalePrompt" and merged["issue_time"] == late["issue_time"]
    assert merged["latitude"] == 43.7 and merged["depth_km"] == 40
    assert merged["summary"] == "震度5強 北海道東方沖 M7.2"


def test_prompt_after_detail_keeps_detail_points():
    detail = parse_quake(_by_type("DetailScale"))
    late = parse_quake(_by_type("ScalePrompt", 4))
    merged = merge_quake(detail, late)
    assert merged["points_total"] == 830 and merged["max_scale_by_pref"] == detail["max_scale_by_pref"]


def test_other_quake_is_not_merged():
    dest = parse_quake(_by_type("Destination"))
    # Same minute, different epicenter: a different earthquake
    other_msg = copy.deepcopy(_by_type("Destination"))
    other_msg["earthquake"]["hypocenter"].update(name="宮城県沖", latitude=38.3, longitude=142.0)
    other_msg["earthquake"]["maxScale"] = 30
    other = parse_quake(other_msg)
    assert merge_quake(dest, other) == other
    # Different origin time
    later = copy.deepcopy(_by_type("ScalePrompt"))
    later["earthquake"]["time"] = "2026/12/18 22:06:00"
    p = parse_quake(later)
    assert merge_quake(dest, p) == p
    assert merge_quake(None, p) == p


def test_known_tsunami_value_overrides_checking():
    prompt = parse_quake(_by_type("ScalePrompt"))
    dest = parse_quake(_by_type("Destination"))
    merged = merge_quake(prompt, dest)
    assert merged["domestic_tsunami"] == "NonEffective"
    assert merged["domestic_tsunami_text"] == dest["domestic_tsunami_text"]


async def test_merge_continues_after_restart(hass, fake_client):
    dest = parse_quake(_by_type("Destination"))
    attrs = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
             for k, v in dest.items() if k not in ("id", "summary")}
    attrs.update(max_scale=50, max_scale_text="震度5強", endpoint="production")
    mock_restore_cache(hass, [State(SENSOR, "震度5強 北海道東方沖 M7.2", attrs)])
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.hub.handle(_by_type("ScalePrompt", 4), False)
    await hass.async_block_till_done()
    s = hass.states.get(SENSOR)
    assert s.state == "震度5強 北海道東方沖 M7.2" and s.attributes["points_total"] == 31


def test_detail_points_survive_several_later_prompts():
    """各地の震度 → 震度速報 → 震源の情報 → 震度速報: 830 点が速報の点に置き換わらない。"""
    detail = parse_quake(_by_type("DetailScale"))
    m = merge_quake(detail, parse_quake(_by_type("ScalePrompt", 3)))
    m = merge_quake(m, parse_quake(_by_type("Destination")))
    m = merge_quake(m, parse_quake(_by_type("ScalePrompt", 4)))
    assert m["points_total"] == 830 and m["issue_type"] == "ScalePrompt"
    assert "scale_source" not in attrs_from(m)
