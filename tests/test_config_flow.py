from custom_components.p2pquake.const import CONF_MAP_HOURS, CONF_SANDBOX, DOMAIN


async def test_user_flow_creates_entry(hass, fake_client):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input={})
    assert result["type"] == "create_entry" and result["data"] == {}
    await hass.async_block_till_done()


async def test_single_instance(hass, setup_entry):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "abort" and result["reason"] == "single_instance_allowed"


async def test_options_defaults_and_save(hass, setup_entry):
    flow = await hass.config_entries.options.async_init(setup_entry.entry_id)
    assert flow["type"] == "form"
    keys = {str(k): k.default() for k in flow["data_schema"].schema}
    assert keys == {CONF_SANDBOX: False, CONF_MAP_HOURS: 24}
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], user_input={CONF_SANDBOX: False, CONF_MAP_HOURS: 48}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert setup_entry.options[CONF_MAP_HOURS] == 48



from custom_components.p2pquake.const import GSI_REVERSE_URL

PLACE = {"name": "Home", "zone": "zone.home", "areas": ["熊本県天草・芦北"], "prefs": []}
ZONE = {"latitude": 32.80, "longitude": 130.71, "radius": 100}


async def _start(hass, entry, name="Home", zone="zone.home", source="user", subentry_id=None):
    ctx = {"source": source} if subentry_id is None else {"source": source, "subentry_id": subentry_id}
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "place"), context=ctx)
    assert r["type"] == "form"
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": name, "zone": zone})
    assert r["type"] == "menu" and r["menu_options"] == ["area_auto", "area_manual"]
    return r


async def _choose(hass, r, option):
    return await hass.config_entries.subentries.async_configure(r["flow_id"], {"next_step_id": option})


def _default(r, key):
    return next(k.default() for k in r["data_schema"].schema if str(k) == key)


async def _add_place(hass, entry, user_input):
    r = await _start(hass, entry, user_input["name"], user_input["zone"])
    r = await _choose(hass, r, "area_manual")
    assert r["type"] == "form" and r["step_id"] == "areas"
    return await hass.config_entries.subentries.async_configure(
        r["flow_id"], {"areas": user_input["areas"], "prefs": user_input["prefs"]}
    )


async def test_add_place(hass, setup_entry):
    r = await _add_place(hass, setup_entry, PLACE)
    assert r["type"] == "create_entry"
    await hass.async_block_till_done()
    (sub,) = setup_entry.subentries.values()
    assert sub.subentry_type == "place" and sub.title == "Home"
    assert dict(sub.data) == {"zone": "zone.home", "areas": ["熊本県天草・芦北"], "prefs": []}


async def test_reconfigure_place(hass, setup_entry):
    await _add_place(hass, setup_entry, PLACE)
    await hass.async_block_till_done()
    (sub,) = setup_entry.subentries.values()
    r = await _start(hass, setup_entry, "Parents", source="reconfigure", subentry_id=sub.subentry_id)
    r = await _choose(hass, r, "area_manual")
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": [], "prefs": ["熊本"]})
    assert r["type"] == "abort" and r["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = setup_entry.subentries[sub.subentry_id]
    assert sub.title == "Parents" and dict(sub.data) == {"zone": "zone.home", "areas": [], "prefs": ["熊本"]}


async def test_place_rejects_unknown_area(hass, setup_entry):
    r = await _add_place(hass, setup_entry, {**PLACE, "areas": ["どこでもない"]})
    assert r["type"] == "form" and r["errors"] == {"areas": "unknown_area"}


async def test_add_place_auto(hass, aioclient_mock, setup_entry):
    hass.states.async_set("zone.home", "0", ZONE)
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "43101"}})
    r = await _choose(hass, await _start(hass, setup_entry), "area_auto")
    assert r["step_id"] == "areas" and _default(r, "areas") == ["熊本県熊本"]
    result = r["description_placeholders"]["result"]
    assert "熊本中央区" in result and "43101" in result and "熊本県熊本" in result
    assert aioclient_mock.call_count == 1
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": ["熊本県熊本"], "prefs": []})
    assert r["type"] == "create_entry" and r["data"]["areas"] == ["熊本県熊本"]
    await hass.async_block_till_done()  # let the reload finish while the fake client is patched


async def test_add_place_auto_fails_goes_manual(hass, aioclient_mock, setup_entry):
    hass.states.async_set("zone.home", "0", ZONE)
    aioclient_mock.get(GSI_REVERSE_URL, json={})
    r = await _choose(hass, await _start(hass, setup_entry), "area_auto")
    assert r["step_id"] == "areas" and _default(r, "areas") == []
    assert r["errors"] == {"base": "lookup_not_found"}


async def test_manual_sends_nothing(hass, aioclient_mock, setup_entry):
    hass.states.async_set("zone.home", "0", ZONE)
    r = await _choose(hass, await _start(hass, setup_entry), "area_manual")
    await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": [], "prefs": []})
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0


async def test_reconfigure_auto_replaces(hass, aioclient_mock, setup_entry):
    hass.states.async_set("zone.home", "0", ZONE)
    await _add_place(hass, setup_entry, PLACE)
    await hass.async_block_till_done()
    (sub,) = setup_entry.subentries.values()
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "43101"}})
    r = await _start(hass, setup_entry, source="reconfigure", subentry_id=sub.subentry_id)
    r = await _choose(hass, r, "area_auto")
    assert _default(r, "areas") == ["熊本県熊本"]
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"areas": ["熊本県熊本"], "prefs": []})
    assert r["type"] == "abort" and r["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert dict(setup_entry.subentries[sub.subentry_id].data)["areas"] == ["熊本県熊本"]


async def test_reconfigure_manual_keeps(hass, setup_entry):
    await _add_place(hass, setup_entry, {**PLACE, "prefs": ["熊本"]})
    await hass.async_block_till_done()
    (sub,) = setup_entry.subentries.values()
    r = await _start(hass, setup_entry, source="reconfigure", subentry_id=sub.subentry_id)
    r = await _choose(hass, r, "area_manual")
    assert _default(r, "areas") == ["熊本県天草・芦北"] and _default(r, "prefs") == ["熊本"]


async def test_auto_without_zone_coordinates(hass, aioclient_mock, setup_entry):
    r = await _choose(hass, await _start(hass, setup_entry, zone="zone.nowhere"), "area_auto")
    assert r["step_id"] == "areas" and r["errors"] == {"base": "lookup_no_zone"}
    assert aioclient_mock.call_count == 0


async def test_reconfigure_auto_clears_prefs(hass, aioclient_mock, setup_entry):
    """自動で調べ直したら、前の「県全体で見る」は外す（別の県へ移したときに古い県が残らない）。"""
    hass.states.async_set("zone.home", "0", ZONE)
    await _add_place(hass, setup_entry, {**PLACE, "prefs": ["東京"]})
    await hass.async_block_till_done()
    (sub,) = setup_entry.subentries.values()
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "43101"}})
    r = await _start(hass, setup_entry, source="reconfigure", subentry_id=sub.subentry_id)
    r = await _choose(hass, r, "area_auto")
    assert _default(r, "prefs") == []


def test_wording_parity():
    """文言: 日本語の言い回しと、英語の地域の説明に気象庁の表の案内があること。"""
    import json
    import pathlib

    base = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "p2pquake"
    ja = json.loads((base / "translations" / "ja.json").read_text(encoding="utf-8"))["config_subentries"]["place"]
    en = json.loads((base / "strings.json").read_text(encoding="utf-8"))["config_subentries"]["place"]
    assert "知らない" not in json.dumps(ja["error"], ensure_ascii=False)
    assert "Japan Meteorological Agency" in en["step"]["areas"]["description"]
