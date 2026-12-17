"""P2P地震情報 の地域コード表（epsp-area.csv、p2pquake/epsp-specifications、MIT）。"""

from __future__ import annotations

import csv
from pathlib import Path

AREA_CSV = Path(__file__).with_name("epsp-area.csv")


def load_area_names() -> dict[int, str]:
    """地域コード（数値）→ 地域名。同期 I/O なので HA では executor で呼ぶ。"""
    names: dict[int, str] = {}
    with open(AREA_CSV, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                names[int(row["地域コード(数値型)"])] = row["地域"]
            except (KeyError, ValueError):
                continue
    return names
