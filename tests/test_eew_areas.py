"""区域の表（気象庁の細分区域 → P2P の府県予報区）。"""

from conftest import load_fixture

from custom_components.p2pquake.eew_areas import eew_pref_names, load_eew_areas


def test_all_p2p_prefs_have_areas():
    areas = load_eew_areas()
    assert len(eew_pref_names()) == 56
    assert set(areas) == set(eew_pref_names())
    assert all(areas[p] for p in areas)


def test_real_eew_names_are_in_table():
    areas = load_eew_areas()
    seen = 0
    for m in load_fixture("prod_history_556.json") + load_fixture("sandbox_history_556.json"):
        for a in m.get("areas") or []:
            assert a["name"] in areas[a["pref"]], (a["pref"], a["name"])
            seen += 1
    assert seen > 0


def test_known_example():
    assert "熊本県天草・芦北" in load_eew_areas()["熊本"]


def test_city_table_covers_all_areas():
    from custom_components.p2pquake.eew_areas import load_city_areas

    cities = load_city_areas()
    all_areas = {a for v in load_eew_areas().values() for a in v}
    assert len(cities) >= 1800
    assert {a for v in cities.values() for a in v} == all_areas


def test_known_cities():
    from custom_components.p2pquake.eew_areas import load_city_areas

    cities = load_city_areas()
    assert cities["13101"] == ["東京都２３区"]
    assert cities["43101"] == ["熊本県熊本"]


def test_split_city():
    from custom_components.p2pquake.eew_areas import load_city_areas

    all_areas = {a for v in load_eew_areas().values() for a in v}
    split = {k: v for k, v in load_city_areas().items() if len(v) > 1}
    assert split and all(set(v) <= all_areas for v in split.values())


def test_known_city_names():
    from custom_components.p2pquake.eew_areas import load_city_names

    names = load_city_names()
    assert names["43101"] == "熊本中央区" and names["13101"] == "東京千代田区"  # JMA の書き方
