"""国土地理院の逆ジオコーダで市町村から地域を引く。"""

import asyncio

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.p2pquake.const import GSI_REVERSE_URL
from custom_components.p2pquake.geocode import LookupFailed, async_lookup_areas

CITIES = {"43101": ["熊本県熊本"], "01101": ["石狩地方中部"], "42202": ["長崎県北部", "長崎県五島"]}


async def lookup(hass, lat=32.80, lon=130.71):
    return await async_lookup_areas(async_get_clientsession(hass), lat, lon, CITIES)


async def test_lookup_success(hass, aioclient_mock):
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "43101", "lv01Nm": "x"}})
    assert await lookup(hass) == ("43101", ["熊本県熊本"])
    (_, url, _, _), = aioclient_mock.mock_calls
    assert dict(url.query) == {"lat": "32.8", "lon": "130.71"}


async def test_lookup_split_city(hass, aioclient_mock):
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "42202"}})
    assert await lookup(hass) == ("42202", ["長崎県北部", "長崎県五島"])


async def test_lookup_sea_is_not_found(hass, aioclient_mock):
    aioclient_mock.get(GSI_REVERSE_URL, json={})
    with pytest.raises(LookupFailed) as e:
        await lookup(hass)
    assert e.value.reason == "not_found"


async def test_lookup_unknown_city(hass, aioclient_mock):
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "99999"}})
    with pytest.raises(LookupFailed) as e:
        await lookup(hass)
    assert e.value.reason == "unknown_city"


async def test_lookup_numeric_hokkaido_code(hass, aioclient_mock):
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": 1101}})
    assert await lookup(hass) == ("01101", ["石狩地方中部"])


@pytest.mark.parametrize("kind", ["500", "text", "timeout"])
async def test_lookup_bad_responses(hass, aioclient_mock, kind):
    if kind == "500":
        aioclient_mock.get(GSI_REVERSE_URL, status=500)
    elif kind == "text":
        aioclient_mock.get(GSI_REVERSE_URL, text="<html>")
    else:
        aioclient_mock.get(GSI_REVERSE_URL, exc=asyncio.TimeoutError())
    with pytest.raises(LookupFailed) as e:
        await lookup(hass)
    assert e.value.reason == "network"


async def test_lookup_rounds_coordinates(hass, aioclient_mock):
    """市町村を決めるのに要る桁（小数 4 桁、約 10 m）だけを送る。"""
    aioclient_mock.get(GSI_REVERSE_URL, json={"results": {"muniCd": "43101"}})
    await lookup(hass, 32.8012345, 130.7098765)
    (_, url, _, _), = aioclient_mock.mock_calls
    assert dict(url.query) == {"lat": "32.8012", "lon": "130.7099"}
