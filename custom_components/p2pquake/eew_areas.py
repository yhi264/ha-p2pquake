"""緊急地震速報の区域の表（気象庁の細分区域を P2P の府県予報区ごとに。tools/build_eew_areas.py で作る）。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .area import AREA_CSV

EEW_AREAS_JSON = Path(__file__).with_name("jma-eew-areas.json")


def load_eew_areas() -> dict[str, list[str]]:
    """P2P の府県予報区 → 細分区域名のリスト。同期 I/O なので HA では executor で呼ぶ。"""
    with open(EEW_AREAS_JSON, encoding="utf-8") as f:
        return json.load(f)["prefs"]


def eew_pref_names() -> list[str]:
    """epsp-area.csv の「EEW 府県予報区」（ファイルの並び順）。同期 I/O。"""
    with open(AREA_CSV, encoding="utf-8-sig", newline="") as f:
        return [r["地域"] for r in csv.DictReader(f) if r.get("地方") == "EEW 府県予報区"]


CITY_AREAS_JSON = Path(__file__).with_name("jma-city-areas.json")


def load_city_areas() -> dict[str, list[str]]:
    """市町村コード 5 桁 → 細分区域名のリスト（まれに 2 つ）。同期 I/O。tools/build_city_areas.py で作る。"""
    with open(CITY_AREAS_JSON, encoding="utf-8") as f:
        return json.load(f)["cities"]


def load_city_names() -> dict[str, str]:
    """市町村コード 5 桁 → 市町村名（気象庁の書き方、例「熊本中央区」）。同期 I/O。"""
    with open(CITY_AREAS_JSON, encoding="utf-8") as f:
        return json.load(f)["names"]
