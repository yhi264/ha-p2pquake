#!/usr/bin/env python3
"""気象庁防災情報 XML のコード表から、市町村コード（5 桁）→ 緊急地震速報の細分区域の表を作る。

使い方: python3 tools/build_city_areas.py [jmaxml_YYYYMMDD_Code.zip]
  引数が無ければ https://xml.kishou.go.jp/tec_material.html から最新のコード表を取る。
出力:   custom_components/p2pquake/jma-city-areas.json
「地震火山関連コード表.xlsx」のシート 24（地震情報／細分区域・市町村等・震度観測点）を読む。
市町村等のコード 7 桁の先頭 5 桁が、国土地理院の逆ジオコーダの muniCd と同じ。
細分区域の名前が jma-eew-areas.json に無ければ止まる。標準ライブラリだけで動く。
"""

from __future__ import annotations

import datetime
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

TEC_URL = "https://xml.kishou.go.jp/tec_material.html"
BASE_URL = "https://xml.kishou.go.jp/"
ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "p2pquake"
NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
WORKBOOK = "地震火山関連コード表.xlsx"
SHEET = "24"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _code_zip() -> tuple[bytes, str]:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        return path.read_bytes(), path.name
    html = _get(TEC_URL).decode("utf-8", "replace")
    name = re.search(r'href="(jmaxml_\d+_Code\.zip)"', html).group(1)
    return _get(BASE_URL + name), name


def _workbook(zip_bytes: bytes) -> bytes:
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    for info in z.infolist():
        name = info.filename
        if not info.flag_bits & 0x800:  # not UTF-8 flagged: cp932 stored as cp437
            name = name.encode("cp437").decode("cp932")
        if name.replace("\\", "/").split("/")[-1] == WORKBOOK:
            return z.read(info)
    raise SystemExit(f"{WORKBOOK} not found in the code zip")


def _rows(xlsx: bytes, sheet: str):
    z = zipfile.ZipFile(io.BytesIO(xlsx))
    strings = [
        "".join(t.text or "" for t in [*si.findall("m:t", NS), *si.findall("m:r/m:t", NS)])
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)
    ]
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
        if s.get("name").strip() == sheet:
            target = rels[s.get("{%s}id" % NS["r"])].lstrip("/").removeprefix("xl/")
            break
    else:
        raise SystemExit(f"sheet {sheet} not found")
    for row in ET.fromstring(z.read("xl/" + target)).iter("{%s}row" % NS["m"]):
        out = {}
        for c in row.findall("m:c", NS):
            col = re.match(r"[A-Z]+", c.get("r")).group()
            v = c.find("m:v", NS)
            if v is None:
                t = c.find("m:is/m:t", NS)
                out[col] = t.text if t is not None else ""
            else:
                out[col] = strings[int(v.text)] if c.get("t") == "s" else v.text
        yield out


def build(zip_bytes: bytes, source: str) -> dict:
    known = {a for v in json.loads((COMPONENT / "jma-eew-areas.json").read_text(encoding="utf-8"))["prefs"].values() for a in v}
    cities: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    area = None
    for row in _rows(_workbook(zip_bytes), SHEET):
        if row.get("B"):
            area = row["B"].strip()
        code = (row.get("D") or "").strip()
        if not (code.isdigit() and len(code) == 7) or area is None:
            continue
        if area not in known:
            raise SystemExit(f"area not in jma-eew-areas.json: {area!r}")
        names.setdefault(code[:5], (row.get("E") or "").strip())
        areas = cities.setdefault(code[:5], [])
        if area not in areas:
            areas.append(area)
    missing = known - {a for v in cities.values() for a in v}
    if missing:
        raise SystemExit(f"areas with no city: {sorted(missing)}")
    return {
        "source": BASE_URL + source,
        "retrieved": datetime.date.today().isoformat(),
        "cities": dict(sorted(cities.items())),
        "names": dict(sorted(names.items())),
    }


def main() -> None:
    data, name = _code_zip()
    table = build(data, name)
    out = COMPONENT / "jma-city-areas.json"
    out.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    split = sum(1 for v in table["cities"].values() if len(v) > 1)
    print(f"{out.name}: {len(table['cities'])} cities ({split} split), {out.stat().st_size} bytes")


if __name__ == "__main__":
    main()
