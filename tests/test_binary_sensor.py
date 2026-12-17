from datetime import timedelta

from homeassistant.core import State
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from conftest import load_fixture
from fixtures.synth import eew_cancel, eew_followup
from test_parse_tsunami import seq_2025_12_08

from custom_components.p2pquake.const import DOMAIN

EEW = "binary_sensor.p2p_eew_active"
TSU = "binary_sensor.p2p_tsunami_active"


def base():
    return load_fixture("prod_history_556.json")[0]


async def tick(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_eew_active_lifecycle(hass, setup_entry, freezer):
    hub = setup_entry.runtime_data.hub
    hub.handle(base(), False)
    await hass.async_block_till_done()
    s = hass.states.get(EEW)
    assert s.state == "on" and s.attributes["event_id"] == "20261119022225" and s.attributes["prefs"] == ["熊本", "鹿児島"]
    await tick(hass, freezer, 150)
    hub.handle(eew_followup(base(), 2, []), False)  # follow-up extends the window
    await hass.async_block_till_done()
    await tick(hass, freezer, 150)
    assert hass.states.get(EEW).state == "on"
    await tick(hass, freezer, 31)
    assert hass.states.get(EEW).state == "off"


async def test_eew_cancel_turns_off(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    hub.handle(base(), False)
    hub.handle(eew_cancel(base()), False)
    await hass.async_block_till_done()
    assert hass.states.get(EEW).state == "off"


async def test_eew_backfill_never_on(hass, setup_entry):
    setup_entry.runtime_data.hub.handle(base(), True)
    await hass.async_block_till_done()
    assert hass.states.get(EEW).state == "off"


async def test_cancel_of_older_event_keeps_newer_on(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    other = load_fixture("sandbox_history_556.json")[0]
    assert other["issue"]["eventId"] != base()["issue"]["eventId"]
    hub.handle(base(), False)
    hub.handle(other, False)
    hub.handle(eew_cancel(base()), False)
    await hass.async_block_till_done()
    s = hass.states.get(EEW)
    assert s.state == "on" and s.attributes["event_id"] == other["issue"]["eventId"]


async def test_eew_not_restored(hass, fake_client):
    mock_restore_cache(hass, [State(EEW, "on", {}), State(TSU, "on", {"level": "watch", "endpoint": "production"})])
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(EEW).state == "off"
    assert hass.states.get(TSU).state == "on" and hass.states.get(TSU).attributes["level"] == "watch"


async def test_unload_cancels_timers(hass, setup_entry, freezer):
    setup_entry.runtime_data.hub.handle(base(), False)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    await tick(hass, freezer, 200)  # must not raise from a dangling timer


async def test_tsunami_active_sequence(hass, setup_entry):
    hub = setup_entry.runtime_data.hub
    states = []
    for m in seq_2025_12_08():
        hub.handle(m, True)  # backfill is reflected for tsunami
        await hass.async_block_till_done()
        states.append(hass.states.get(TSU).state)
    assert states == ["on", "on", "on", "off"]
