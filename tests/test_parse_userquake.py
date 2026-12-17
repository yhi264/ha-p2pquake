from conftest import load_fixture

from custom_components.p2pquake.area import load_area_names
from custom_components.p2pquake.parse import parse_userquake_evaluation


def test_area_names():
    names = load_area_names()
    assert names[10] == "北海道 石狩" and names[900] == "地域未設定" and len(names) > 100


def test_all_real_9611():
    names = load_area_names()
    for m in load_fixture("prod_history_9611.json"):
        u = parse_userquake_evaluation(m, names)
        assert u["summary"] == f'{m["count"]}件 信頼度 {m["confidence"]:.2f}'
        assert u["areas_total"] == len(m["area_confidences"])
        assert len(u["areas"]) == min(50, len(m["area_confidences"]))
        confs = [a["confidence"] for a in u["areas"]]
        assert confs == sorted(confs, reverse=True)


def test_area_name_lookup_and_unknown_code():
    m = {"id": "x", "code": 9611, "time": "2026/12/07 23:11:48.906", "count": 3, "confidence": 0.97,
         "started_at": "2026/12/07 23:11:38.641", "updated_at": "2026/12/07 23:11:48.807",
         "area_confidences": {"250": {"confidence": 0.5, "count": 2, "display": "C"},
                              "99999": {"confidence": 0.1, "count": 1, "display": "E"}}}
    u = parse_userquake_evaluation(m, {250: "茨城県北部"})
    assert u["areas"][0] == {"code": 250, "name": "茨城県北部", "confidence": 0.5, "count": 2, "display": "C"}
    assert u["areas"][1]["name"] is None and u["started_at"].tzinfo is not None
