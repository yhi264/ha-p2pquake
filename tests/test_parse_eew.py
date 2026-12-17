from conftest import load_fixture
from fixtures.synth import eew_cancel, eew_followup

from custom_components.p2pquake.parse import parse_eew, parse_eew_detection


def base():
    return load_fixture("prod_history_556.json")[0]


def test_real_prod_556():
    e = parse_eew(base())
    assert e["event_id"] == "20261119022225" and e["serial"] == 1 and e["assumed_hypocenter"] is True
    assert e["hypocenter"] == "熊本県天草・芦北地方" and e["reduce_name"] == "熊本県"
    assert e["magnitude"] is None and e["depth_km"] is None  # placeholders under 仮定震源要素
    assert e["prefs"] == ["熊本", "鹿児島"]
    a = e["areas"][0]
    assert a["scale_text"] == "震度5弱以上" and a["scale_from"] == 45 and a["scale_to"] == 99
    assert a["kind_code"] == "19" and "kind_text" not in a
    assert e["kind_texts"] == {"19": "緊急地震速報（警報） 主要動の到達予想なし（PLUM法による予想）"}
    assert a["arrival_time"].tzinfo is not None
    assert e["max_predicted_scale"] == 45 and e["max_predicted_scale_text"] == "震度5弱"
    assert e["summary"] == "緊急地震速報（警報） 熊本県天草・芦北地方 第1報"
    assert e["test"] is False and e["cancelled"] is False


def test_followup():
    m = eew_followup(base(), 2, [{"pref": "宮崎", "name": "宮崎県北部平野部", "scaleFrom": 40, "scaleTo": 40,
                                  "kindCode": "10", "arrivalTime": "2026/11/19 02:22:35"}])
    e = parse_eew(m)
    assert e["serial"] == 2 and e["summary"].endswith("第2報") and e["prefs"][-1] == "宮崎"
    assert e["areas"][-1]["scale_text"] == "震度4"
    assert set(e["kind_texts"]) == {"10", "19"}


def test_scale_range_text():
    m = eew_followup(base(), 2, [{"pref": "宮崎", "name": "宮崎県北部平野部", "scaleFrom": 40, "scaleTo": 45,
                                  "kindCode": "10", "arrivalTime": None}])
    assert parse_eew(m)["areas"][-1]["scale_text"] == "震度4〜震度5弱"


def test_cancel():
    e = parse_eew(eew_cancel(base()))
    assert e["cancelled"] and e["summary"] == "緊急地震速報 取消" and e["latitude"] is None and e["areas"] == []
    assert e["event_id"] == "20261119022225"


def test_all_sandbox_556():
    for m in load_fixture("sandbox_history_556.json"):
        e = parse_eew(m)
        assert e["areas"] and e["summary"].startswith("緊急地震速報（警報）")


def test_detection():
    d = parse_eew_detection(load_fixture("prod_history_554.json")[0])
    assert d["type"] == "Full" and d["time"].tzinfo is not None
