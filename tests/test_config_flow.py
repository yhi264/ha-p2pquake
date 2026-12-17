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


PLACE = {"name": "Home", "zone": "zone.home", "areas": ["熊本県天草・芦北"], "prefs": []}


async def _add_place(hass, entry, user_input):
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "place"), context={"source": "user"})
    assert r["type"] == "form"
    return await hass.config_entries.subentries.async_configure(r["flow_id"], user_input)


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
    r = await hass.config_entries.subentries.async_init(
        (setup_entry.entry_id, "place"), context={"source": "reconfigure", "subentry_id": sub.subentry_id}
    )
    assert r["type"] == "form"
    r = await hass.config_entries.subentries.async_configure(
        r["flow_id"], {"name": "Parents", "zone": "zone.home", "areas": [], "prefs": ["熊本"]}
    )
    assert r["type"] == "abort" and r["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = setup_entry.subentries[sub.subentry_id]
    assert sub.title == "Parents" and dict(sub.data) == {"zone": "zone.home", "areas": [], "prefs": ["熊本"]}


async def test_place_rejects_unknown_area(hass, setup_entry):
    r = await _add_place(hass, setup_entry, {**PLACE, "areas": ["どこでもない"]})
    assert r["type"] == "form" and r["errors"] == {"areas": "unknown_area"}
