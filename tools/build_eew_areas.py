#!/usr/bin/env python3
"""気象庁「緊急地震速報や震度情報で用いる区域の名称」から、府県予報区 → 細分区域の表を作る。

使い方: python3 tools/build_eew_areas.py [保存済みの HTML]
出力:   custom_components/p2pquake/jma-eew-areas.json
府県予報区の名前は P2P地震情報 の形（epsp-area.csv の「EEW 府県予報区」）にそろえる。
対応しない名前があれば止まる（表を手で直さない）。
"""

from __future__ import annotations

import csv
import datetime
import json
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

URL = "https://www.jma.go.jp/jma/kishou/know/jishin/joho/shindo-name.html"
ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "p2pquake"
# JMA name -> epsp-area.csv name, where they differ
PREF_ALIASES = {"奄美群島": "奄美(群島)"}


class _TableParser(HTMLParser):
    """最初の <table> の行を、rowspan を展開して読む。"""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_table = False
        self._done = False
        self._row: list[tuple[str, int]] | None = None
        self._cell: list[str] | None = None
        self._span = 1

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        if tag == "table":
            self._in_table = True
        elif self._in_table and tag == "tr":
            self._row = []
        elif self._in_table and tag in ("td", "th") and self._row is not None:
            self._cell = []
            self._span = int(dict(attrs).get("rowspan") or 1)

    def handle_endtag(self, tag):
        if self._done:
            return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(("".join(self._cell).strip(), self._span))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)  # type: ignore[arg-type]
            self._row = None
        elif tag == "table" and self._in_table:
            self._done = True

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _expand(raw_rows: list[list[tuple[str, int]]], width: int) -> list[list[str]]:
    """rowspan を展開して width 列の表にする。"""
    pending: dict[int, tuple[str, int]] = {}
    out = []
    for raw in raw_rows:
        cells = iter(raw)
        row = []
        for col in range(width):
            if col in pending:
                text, left = pending[col]
                row.append(text)
                if left > 1:
                    pending[col] = (text, left - 1)
                else:
                    del pending[col]
                continue
            text, span = next(cells, ("", 1))
            row.append(text)
            if span > 1:
                pending[col] = (text, span - 1)
        out.append(row)
    return out


def p2p_pref_names() -> list[str]:
    with open(COMPONENT / "epsp-area.csv", encoding="utf-8-sig", newline="") as f:
        return [r["地域"] for r in csv.DictReader(f) if r["地方"] == "EEW 府県予報区"]


def build(html: str) -> dict:
    p = _TableParser()
    p.feed(html)
    header, *body = p.rows
    if [h for h, _ in header][1:3] != ["緊急地震速報で用いる府県予報区の名称", "緊急地震速報や震度情報で用いる区域名"]:
        raise SystemExit(f"unexpected table header: {header}")
    rows = _expand(body, len(header))
    p2p = p2p_pref_names()
    prefs: dict[str, list[str]] = {name: [] for name in p2p}
    for row in rows:
        pref, area = PREF_ALIASES.get(row[1], row[1]), row[2]
        if pref not in prefs:
            raise SystemExit(f"JMA pref not in epsp-area.csv: {pref!r}")
        if area and area not in prefs[pref]:
            prefs[pref].append(area)
    empty = [k for k, v in prefs.items() if not v]
    if empty:
        raise SystemExit(f"P2P prefs with no areas: {empty}")
    return {"source": URL, "retrieved": datetime.date.today().isoformat(), "prefs": prefs}


def main() -> None:
    if len(sys.argv) > 1:
        html = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode("utf-8")
    table = build(html)
    out = COMPONENT / "jma-eew-areas.json"
    out.write_text(json.dumps(table, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{out.name}: {len(table['prefs'])} prefs, {sum(map(len, table['prefs'].values()))} areas")


if __name__ == "__main__":
    main()
