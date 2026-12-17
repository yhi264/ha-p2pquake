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
