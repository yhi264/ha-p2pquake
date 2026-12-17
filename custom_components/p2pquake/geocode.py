"""国土地理院の逆ジオコーダで緯度・経度から市町村を引き、緊急地震速報の細分区域に直す。

送る座標は小数 4 桁（約 10 m）に丸める。ログに座標を出さない。

地点の設定で「地域を自動で調べる」を選んだときにだけ呼ぶ（緯度・経度を国土地理院へ 1 回送る）。
"""

from __future__ import annotations

import asyncio
import logging

import aiohttp

from .const import GSI_REVERSE_URL, GSI_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class LookupFailed(Exception):
    """引けなかった。reason は network / not_found / unknown_city。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def async_lookup_areas(
    session: aiohttp.ClientSession, lat: float, lon: float, city_areas: dict[str, list[str]]
) -> tuple[str, list[str]]:
    """(市町村コード 5 桁, 細分区域のリスト) を返す。引けなければ LookupFailed。"""
    try:
        async with asyncio.timeout(GSI_TIMEOUT):
            async with session.get(
                GSI_REVERSE_URL, params={"lat": str(round(lat, 4)), "lon": str(round(lon, 4))}
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("GSI reverse geocoder failed: %s", type(err).__name__)
        raise LookupFailed("network") from err
    results = data.get("results") if isinstance(data, dict) else None
    code = results.get("muniCd") if isinstance(results, dict) else None
    if code in (None, ""):
        raise LookupFailed("not_found")
    code = str(code).strip().zfill(5)
    areas = city_areas.get(code)
    if not areas:
        raise LookupFailed("unknown_city")
    return code, list(areas)
