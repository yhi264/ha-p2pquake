from conftest import load_fixture

from custom_components.p2pquake.const import TSUNAMI_LEVELS
from custom_components.p2pquake.parse import parse_tsunami


def seq_2025_12_08():
    msgs = sorted(load_fixture("prod_jma_tsunami.json"), key=lambda m: m["time"])
    return [m for m in msgs if "2025/12/08 23" <= m["time"] <= "2025/12/09 06:21"]


def test_real_sequence_2025_12_08():
    assert [parse_tsunami(m)["level"] for m in seq_2025_12_08()] == ["watch", "warning", "watch", "none"]


def test_areas_detail():
    t = parse_tsunami(seq_2025_12_08()[1])
    a = next(a for a in t["areas"] if a["grade"] == "Warning")
    assert "grade_text" not in a and a["max_height"] == "３ｍ" and a["max_height_value"] == 3
    assert t["level_text"] == "津波警報" and t["issue_time"].tzinfo is not None
    assert len(t["areas"]) == len(seq_2025_12_08()[1]["areas"])


def test_all_real_552_parse():
    for m in load_fixture("prod_jma_tsunami.json") + load_fixture("sandbox_history_552.json"):
        t = parse_tsunami(m)
        assert t["level"] in TSUNAMI_LEVELS and (t["cancelled"] is False or t["areas"] == [])


def test_unknown_grade_is_undetermined():
    m = {"id": "x", "code": 552, "time": "2026/01/01 00:00:00", "cancelled": False,
         "issue": {"source": "気象庁", "time": "2026/01/01 00:00:00", "type": "Focus"},
         "areas": [{"name": "岩手県", "grade": "Unknown", "immediate": False}]}
    t = parse_tsunami(m)
    assert t["level"] == "undetermined" and t["areas"][0]["arrival_time"] is None
