from pytest_homeassistant.common import MockConfigEntry, async_capture_events

from custom_components.p2pquake.const import (
    CONF_MAP_HOURS,
    CONF_SANDBOX,
    DOMAIN,
    EVENT_MESSAGE,
    SANDBOX_HISTORY_URL,
    SANDBOX_WS_URL,
    WS_URL,
)


async def test_setup_and_unload(hass, fake_client):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert fake_client.running == 1 and fake_client.instances[0].ws_url == WS_URL
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert fake_client.running == 0 and fake_client.instances[0].cancelled


async def test_options_reload_keeps_one_connection(hass, setup_entry, fake_client):
    flow = await hass.config_entries.options.async_init(setup_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], user_input={CONF_SANDBOX: True, CONF_MAP_HOURS: 24}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert fake_client.running == 1
    assert fake_client.instances[-1].ws_url == SANDBOX_WS_URL
    assert fake_client.instances[-1].history_url == SANDBOX_HISTORY_URL
    assert fake_client.instances[0].cancelled


async def test_event_fired_not_for_backfill_and_bad_messages_ok(hass, setup_entry):
    events = async_capture_events(hass, EVENT_MESSAGE)
    hub = setup_entry.runtime_data.hub
    hub.handle({"id": "a", "code": 561, "time": "2026/12/09 08:16:27.234", "area": 152}, False)
    hub.handle({"id": "b", "code": 561, "time": "2026/12/09 08:16:27.234", "area": 152}, True)
    hub.handle({"id": "c", "code": 12345}, False)
    hub.handle({"id": "d", "code": 551}, False)  # required keys missing: must not raise
    hub.handle({"id": "e", "code": 556, "test": True, "issue": {}, "cancelled": False}, False)
    await hass.async_block_till_done()
    assert [e.data["id"] for e in events] == ["a", "c", "d", "e"]
    assert events[0].data["area"] == 152 and events[0].data["code"] == 561
    assert "eew" not in hub.latest  # test message does not update state


async def test_hub_latest_and_message_time(hass, setup_entry):
    from conftest import load_fixture

    hub = setup_entry.runtime_data.hub
    m = load_fixture("prod_history_556.json")[0]
    hub.handle(m, True)
    assert hub.latest["eew"]["event_id"] == "20261119022225"
    assert hub.latest["eew"]["message_time"].isoformat().startswith("2026-11-19T02:22:30")


async def test_backfill_batch_writes_newest_only(hass, setup_entry):
    from homeassistant.const import EVENT_STATE_CHANGED
    from test_parse_tsunami import seq_2025_12_08

    changes = async_capture_events(hass, EVENT_STATE_CHANGED)
    events = async_capture_events(hass, EVENT_MESSAGE)
    setup_entry.runtime_data.hub.handle_backfill(seq_2025_12_08())
    await hass.async_block_till_done()
    tsu = [e for e in changes if e.data["entity_id"] == "sensor.p2p_tsunami_jp"]
    act = [e for e in changes if e.data["entity_id"] == "binary_sensor.p2p_tsunami_active"]
    assert [e.data["new_state"].state for e in tsu] == ["none"]
    assert all(e.data["new_state"].state == "off" for e in act)
    assert events == []


async def test_backfill_older_than_latest_ignored(hass, setup_entry):
    from test_parse_tsunami import seq_2025_12_08

    hub = setup_entry.runtime_data.hub
    watch, warning, *_ = seq_2025_12_08()
    hub.handle(warning, False)
    hub.handle_backfill([watch])
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_tsunami_jp").state == "warning"
    assert hub.latest["tsunami"]["level"] == "warning"


async def test_backfill_newer_than_latest_applied(hass, setup_entry):
    from test_parse_tsunami import seq_2025_12_08

    hub = setup_entry.runtime_data.hub
    watch, warning, *_ = seq_2025_12_08()
    hub.handle(watch, False)
    hub.handle_backfill([warning])
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_tsunami_jp").state == "warning"


async def test_sandbox_state_not_restored_in_production(hass, fake_client):
    from test_parse_tsunami import seq_2025_12_08

    entry = MockConfigEntry(domain=DOMAIN, data={}, options={CONF_SANDBOX: True, CONF_MAP_HOURS: 24})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.hub.handle(seq_2025_12_08()[1], False)  # warning, received from the sandbox
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_tsunami_jp").state == "warning"
    hass.config_entries.async_update_entry(entry, options={CONF_SANDBOX: False, CONF_MAP_HOURS: 24})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_tsunami_jp").state != "warning"
    assert hass.states.get("binary_sensor.p2p_tsunami_active").state == "off"
    assert fake_client.instances[-1].tsunami_url.startswith("https://api.p2pquake.net/")


async def test_same_endpoint_state_restored_on_reload(hass, setup_entry):
    from test_parse_tsunami import seq_2025_12_08

    setup_entry.runtime_data.hub.handle(seq_2025_12_08()[1], False)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(setup_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.p2p_tsunami_jp").state == "warning"
    assert hass.states.get("binary_sensor.p2p_tsunami_active").state == "on"
