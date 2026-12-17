"""recorder は 16 KB を超える属性を保存しない。最大級の電文でも収まることを確かめる。"""

import copy
import json

from conftest import load_fixture
from homeassistant.helpers.json import JSONEncoder

from custom_components.p2pquake.area import load_area_names
from custom_components.p2pquake.entity import attrs_from
from custom_components.p2pquake.parse import parse_eew, parse_tsunami, parse_userquake_evaluation

LIMIT = 16384


def size(parsed):
    return len(json.dumps(attrs_from(parsed), cls=JSONEncoder, ensure_ascii=False).encode())


def test_eew_60_areas():
    m = copy.deepcopy(load_fixture("prod_history_556.json")[0])
    a = m["areas"][0]
    m["areas"] = [dict(a, name=f"北海道オホーツク海側網走地方{i:02d}", pref="北海道道東") for i in range(60)]
    assert size(parse_eew(m)) < LIMIT


def test_tsunami_66_areas():
    msgs = load_fixture("prod_jma_tsunami.json")
    a = next(a for m in msgs for a in m.get("areas", []) if a.get("firstHeight", {}).get("arrivalTime"))
    m = copy.deepcopy(next(m for m in msgs if m.get("areas")))
    m["areas"] = [dict(a, name=f"北海道太平洋沿岸東部その{i:02d}", grade="MajorWarning",
                       firstHeight={"arrivalTime": "2026/04/20 17:30:00", "condition": "第１波の到達を確認"})
                  for i in range(66)]
    assert size(parse_tsunami(m)) < LIMIT


def test_userquake_all_areas():
    names = load_area_names()
    m = copy.deepcopy(next(m for m in load_fixture("prod_history_9611.json") if m["area_confidences"]))
    m["area_confidences"] = {str(c): {"confidence": 0.123456789, "count": 12, "display": "E"} for c in names}
    assert size(parse_userquake_evaluation(m, names)) < LIMIT


def test_place_target_60_areas():
    from custom_components.p2pquake.place import PlaceTracker

    m = copy.deepcopy(load_fixture("prod_history_556.json")[0])
    a = m["areas"][0]
    m["areas"] = [dict(a, name=f"北海道オホーツク海側網走地方{i:02d}", pref="北海道道東") for i in range(60)]
    target = PlaceTracker._target_dict("e1", parse_eew(m), parse_eew(m)["areas"])
    assert len(target["matched"]) == 60
    assert len(json.dumps(target, cls=JSONEncoder, ensure_ascii=False).encode()) < LIMIT
