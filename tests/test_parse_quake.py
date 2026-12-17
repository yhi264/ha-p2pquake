import json

from conftest import load_fixture

from custom_components.p2pquake.parse import parse_quake, scale_text


def _all():
    return load_fixture("prod_history_551.json") + load_fixture("sandbox_history_551.json")


def test_all_real_551_parse():
    for m in _all():
        q = parse_quake(m)
        assert q["id"] == m["id"] and q["summary"]


def test_missing_markers_become_none():
    m = next(m for m in _all() if m["issue"]["type"] == "ScalePrompt")
    q = parse_quake(m)
    assert q["latitude"] is None and q["longitude"] is None
    assert q["magnitude"] is None and q["depth_km"] is None
    assert q["summary"] == f'{scale_text(m["earthquake"]["maxScale"])} 震源調査中'


def test_summary_normal():
    m = next(m for m in load_fixture("prod_history_551.json") if m["issue"]["type"] == "DetailScale")
    q = parse_quake(m)
    h = m["earthquake"]["hypocenter"]
    assert q["summary"] == f'{scale_text(m["earthquake"]["maxScale"])} {h["name"]} M{h["magnitude"]:.1f}'
    assert q["issue_type_text"] == "各地の震度に関する情報"
    assert q["origin_time"].tzinfo is not None


def test_summary_foreign():
    m = next(m for m in load_fixture("prod_history_551.json") if m["issue"]["type"] == "Foreign")
    q = parse_quake(m)
    assert q["summary"].startswith("遠地 ") and m["earthquake"]["hypocenter"]["name"] in q["summary"]


def test_points_capped_and_sorted():
    m = max(_all(), key=lambda m: len(m.get("points", [])))
    q = parse_quake(m)
    assert q["points_total"] == len(m["points"]) == 305
    assert len(q["points"]) == 100
    scales = [p["scale"] for p in q["points"]]
    assert scales == sorted(scales, reverse=True)
    assert q["points"][0]["scale_text"] == scale_text(scales[0])
    prefs = {p["pref"] for p in m["points"]}
    assert set(q["max_scale_by_pref"]) == prefs
    assert max(q["max_scale_by_pref"].values()) == m["earthquake"]["maxScale"]


def test_tsunami_texts():
    m = next(m for m in _all() if m["earthquake"].get("domesticTsunami") == "Checking")
    assert parse_quake(m)["domestic_tsunami_text"] == "調査中"


def test_attributes_under_16kb():
    for m in _all():
        assert len(json.dumps(parse_quake(m), default=str, ensure_ascii=False).encode()) < 16384
