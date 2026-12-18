"""P2P地震情報 の電文を正規化する純粋関数（HA に依存しない）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .const import (
    DOMESTIC_TSUNAMI_TEXT,
    EEW_KIND_TEXT,
    FOREIGN_TSUNAMI_TEXT,
    ISSUE_TYPE_TEXT,
    POINTS_MAX,
    USERQUAKE_AREAS_MAX,
    SCALE_TEXT,
    TSUNAMI_GRADE_LEVEL,
    TSUNAMI_LEVEL_TEXT,
    TSUNAMI_LEVELS,
)

JST = ZoneInfo("Asia/Tokyo")


def parse_time(s: str | None) -> datetime | None:
    """`yyyy/MM/dd HH:mm:ss(.fff)` を JST 付きの datetime にする。読めなければ None。"""
    if not s or not isinstance(s, str):
        return None
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt).replace(tzinfo=JST)
        except ValueError:
            continue
    return None


def scale_text(v: float | int | None) -> str | None:
    """震度の数値を日本語にする。99（〜程度以上）と None は None。"""
    if v is None:
        return None
    try:
        key = int(v)
    except (TypeError, ValueError):
        return None
    return SCALE_TEXT.get(key)


def none_if_missing(v: Any, *missing: Any) -> Any:
    """値が無い印（-200, -1 など）を None にする。"""
    if v is None or v in missing:
        return None
    return v


def _join(*parts: str | None) -> str:
    return " ".join(p for p in parts if p)


def _mag_text(mag: float | None) -> str | None:
    return f"M{mag:.1f}" if mag is not None else None


def _quake_summary(issue_type: str | None, max_scale_text: str | None, hypo_name: str | None,
                   mag: float | None) -> str:
    """地震情報の要約。震源の無い震度速報だけ「震源調査中」と書く。"""
    if issue_type == "Foreign":
        summary = _join("遠地", hypo_name, _mag_text(mag))
    elif issue_type == "ScalePrompt" and hypo_name is None:
        summary = _join(max_scale_text, "震源調査中")
    else:
        summary = _join(max_scale_text, hypo_name, _mag_text(mag))
    return summary or ISSUE_TYPE_TEXT.get(issue_type, "地震情報")


# Groups of parsed 551 fields that travel together when merging reports of one quake
_HYPO_KEYS = ("hypocenter", "latitude", "longitude", "depth_km", "magnitude")
_SCALE_KEYS = ("max_scale", "max_scale_text", "points", "points_total", "max_scale_by_pref")
# Issue types whose observation points are the full list (a later prompt is narrower)
_FULL_SCALE_TYPES = ("DetailScale", "ScaleAndDestination")
# Tsunami values that mean "not stated in this report"
_TSUNAMI_UNSTATED = (None, "Checking", "Unknown")


def _same_quake(prev: dict, new: dict) -> bool:
    if prev.get("origin_time") is None or prev.get("origin_time") != new.get("origin_time"):
        return False
    a, b = prev.get("hypocenter"), new.get("hypocenter")
    return a is None or b is None or a == b


def merge_quake(prev: dict | None, new: dict) -> dict:
    """同じ地震の前の地震情報に、新しい 551 を重ねる（全国の地震センサー用）。

    震度速報には震源・M・津波の欄が無く、震源に関する情報には震度が無い。その電文に
    無い値は前の値を残す。発表の種類・時刻などは新しい電文のもの。別の地震なら new のまま。
    """
    if prev is None or not _same_quake(prev, new):
        return new
    merged = dict(new)
    if new.get("hypocenter") is None and new.get("latitude") is None and prev.get("hypocenter") is not None:
        for k in _HYPO_KEYS:
            merged[k] = prev.get(k)
    # Which report type the scale group came from (not an attribute; after a restart the
    # restored issue_type stands in)
    prev_source = prev.get("scale_source") or prev.get("issue_type")
    keep_prev_scale = new.get("max_scale") is None or (
        new.get("issue_type") == "ScalePrompt" and prev_source in _FULL_SCALE_TYPES
    )
    if keep_prev_scale and prev.get("max_scale") is not None:
        for k in _SCALE_KEYS:
            merged[k] = prev.get(k)
        merged["scale_source"] = prev_source
    else:
        merged["scale_source"] = new.get("issue_type")
    for k in ("domestic_tsunami", "foreign_tsunami"):
        if new.get(k) in _TSUNAMI_UNSTATED and prev.get(k) not in _TSUNAMI_UNSTATED:
            merged[k] = prev.get(k)
            merged[f"{k}_text"] = prev.get(f"{k}_text")
    merged["summary"] = _quake_summary(
        merged.get("issue_type"), merged.get("max_scale_text"), merged.get("hypocenter"), merged.get("magnitude")
    )
    return merged


def parse_quake(msg: dict) -> dict:
    """551（地震情報）を正規化する。"""
    issue = msg.get("issue") or {}
    eq = msg.get("earthquake") or {}
    hypo = eq.get("hypocenter") or {}
    issue_type = issue.get("type")

    lat = none_if_missing(hypo.get("latitude"), -200)
    lon = none_if_missing(hypo.get("longitude"), -200)
    if lat is None or lon is None:
        lat = lon = None
    depth = none_if_missing(hypo.get("depth"), -1)
    mag = none_if_missing(hypo.get("magnitude"), -1)
    max_scale = none_if_missing(eq.get("maxScale"), -1)
    hypo_name = hypo.get("name") or None

    raw_points = [p for p in (msg.get("points") or []) if isinstance(p, dict)]
    max_by_pref: dict[str, int] = {}
    for p in raw_points:
        pref, sc = p.get("pref"), p.get("scale")
        if pref is None or sc is None:
            continue
        if sc > max_by_pref.get(pref, -1):
            max_by_pref[pref] = sc
    points = [
        {
            "pref": p.get("pref"),
            "addr": p.get("addr"),
            "scale": p.get("scale"),
            "scale_text": scale_text(p.get("scale")),
        }
        for p in sorted(raw_points, key=lambda p: p.get("scale") or 0, reverse=True)[:POINTS_MAX]
    ]

    max_scale_text = scale_text(max_scale)
    summary = _quake_summary(issue_type, max_scale_text, hypo_name, mag)

    domestic = eq.get("domesticTsunami")
    foreign = eq.get("foreignTsunami")
    return {
        "id": msg.get("id"),
        "issue_type": issue_type,
        "issue_type_text": ISSUE_TYPE_TEXT.get(issue_type),
        "issue_time": parse_time(issue.get("time")),
        "correct": issue.get("correct"),
        "origin_time": parse_time(eq.get("time")),
        "hypocenter": hypo_name,
        "latitude": lat,
        "longitude": lon,
        "depth_km": depth,
        "magnitude": mag,
        "max_scale": max_scale,
        "max_scale_text": max_scale_text,
        "domestic_tsunami": domestic,
        "domestic_tsunami_text": DOMESTIC_TSUNAMI_TEXT.get(domestic),
        "foreign_tsunami": foreign,
        "foreign_tsunami_text": FOREIGN_TSUNAMI_TEXT.get(foreign),
        "free_form_comment": (msg.get("comments") or {}).get("freeFormComment") or None,
        "points": points,
        "points_total": len(raw_points),
        "max_scale_by_pref": max_by_pref,
        "summary": summary,
    }


def parse_tsunami(msg: dict) -> dict:
    """552（津波予報）を正規化する。"""
    issue = msg.get("issue") or {}
    cancelled = bool(msg.get("cancelled"))
    areas = []
    if not cancelled:
        for a in msg.get("areas") or []:
            if not isinstance(a, dict):
                continue
            first = a.get("firstHeight") or {}
            maxh = a.get("maxHeight") or {}
            grade = a.get("grade")
            areas.append(
                {
                    "name": a.get("name"),
                    "grade": grade,
                    "immediate": a.get("immediate"),
                    "arrival_time": parse_time(first.get("arrivalTime")),
                    "condition": first.get("condition"),
                    "max_height": maxh.get("description"),
                    "max_height_value": maxh.get("value"),
                }
            )
    level = "none"
    for a in areas:
        lv = TSUNAMI_GRADE_LEVEL.get(a["grade"], "undetermined")
        if TSUNAMI_LEVELS.index(lv) > TSUNAMI_LEVELS.index(level):
            level = lv
    return {
        "id": msg.get("id"),
        "issue_time": parse_time(issue.get("time")),
        "cancelled": cancelled,
        "level": level,
        "level_text": TSUNAMI_LEVEL_TEXT[level],
        "areas": areas,
    }


def _int_or_none(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _range_text(sf: int | None, st: int | None) -> str | None:
    """予測震度の幅を 1 つの文字列にする（「震度5弱以上」「震度4〜震度5弱」「震度4」）。"""
    sf_text = scale_text(sf)
    if st == 99:
        return f"{sf_text}以上" if sf_text else None
    st_text = scale_text(st)
    if sf_text is None or st_text is None or sf == st:
        return sf_text or st_text
    return f"{sf_text}〜{st_text}"


def parse_eew(msg: dict) -> dict:
    """556（緊急地震速報〔警報〕）を正規化する。取消は地震の項目が None。"""
    issue = msg.get("issue") or {}
    cancelled = bool(msg.get("cancelled"))
    eq = (msg.get("earthquake") or {}) if not cancelled else {}
    hypo = eq.get("hypocenter") or {}

    lat = none_if_missing(hypo.get("latitude"), -200)
    lon = none_if_missing(hypo.get("longitude"), -200)
    if lat is None or lon is None:
        lat = lon = None
    depth = none_if_missing(hypo.get("depth"), -1)
    depth = int(depth) if depth is not None else None
    mag = none_if_missing(hypo.get("magnitude"), -1)

    areas = []
    prefs: list[str] = []
    kind_texts: dict[str, str] = {}
    if not cancelled:
        for a in msg.get("areas") or []:
            if not isinstance(a, dict):
                continue
            sf = _int_or_none(a.get("scaleFrom"))
            st = _int_or_none(a.get("scaleTo"))
            kind = a.get("kindCode")
            if kind is not None and str(kind) in EEW_KIND_TEXT:
                kind_texts[str(kind)] = EEW_KIND_TEXT[str(kind)]
            areas.append(
                {
                    "pref": a.get("pref"),
                    "name": a.get("name"),
                    "scale_from": sf,
                    "scale_to": st,
                    "scale_text": _range_text(sf, st),
                    "kind_code": kind,
                    "arrival_time": parse_time(a.get("arrivalTime")),
                }
            )
            pref = a.get("pref")
            if pref and pref not in prefs:
                prefs.append(pref)

    known = [a["scale_from"] for a in areas if a["scale_from"] is not None and a["scale_from"] >= 0]
    max_pred = max(known) if known else None
    serial = _int_or_none(issue.get("serial"))
    hypo_name = hypo.get("name") or None
    condition = eq.get("condition") or None
    if condition == "仮定震源要素":
        # Magnitude and depth are placeholders for an assumed hypocenter
        mag = depth = None

    if cancelled:
        summary = "緊急地震速報 取消"
    else:
        summary = _join("緊急地震速報（警報）", hypo_name, f"第{serial}報" if serial is not None else None)

    return {
        "id": msg.get("id"),
        "test": bool(msg.get("test")),
        "cancelled": cancelled,
        "event_id": issue.get("eventId"),
        "serial": serial,
        "issue_time": parse_time(issue.get("time")),
        "condition": condition,
        "assumed_hypocenter": condition == "仮定震源要素",
        "origin_time": parse_time(eq.get("originTime")),
        "arrival_time": parse_time(eq.get("arrivalTime")),
        "hypocenter": hypo_name,
        "reduce_name": hypo.get("reduceName") or None,
        "latitude": lat,
        "longitude": lon,
        "depth_km": depth,
        "magnitude": mag,
        "areas": areas,
        "max_predicted_scale": max_pred,
        "max_predicted_scale_text": scale_text(max_pred),
        "kind_texts": kind_texts,
        "prefs": prefs,
        "summary": summary,
    }


def parse_eew_detection(msg: dict) -> dict:
    """554（緊急地震速報の発表検出）を正規化する。"""
    return {"id": msg.get("id"), "time": parse_time(msg.get("time")), "type": msg.get("type")}


def parse_userquake_evaluation(msg: dict, area_names: dict[int, str]) -> dict:
    """9611（地震感知情報の解析結果）を正規化する。地域は信頼度の降順。"""
    areas = []
    for code, v in (msg.get("area_confidences") or {}).items():
        if not isinstance(v, dict):
            continue
        c = _int_or_none(code)
        areas.append(
            {
                "code": c,
                "name": area_names.get(c) if c is not None else None,
                "confidence": v.get("confidence"),
                "count": v.get("count"),
                "display": v.get("display"),
            }
        )
    areas.sort(key=lambda a: a["confidence"] if a["confidence"] is not None else -999, reverse=True)
    areas_total = len(areas)
    areas = areas[:USERQUAKE_AREAS_MAX]
    count = msg.get("count")
    confidence = msg.get("confidence")
    summary = _join(
        f"{count}件" if count is not None else None,
        f"信頼度 {confidence:.2f}" if isinstance(confidence, (int, float)) else None,
    ) or "地震感知情報"
    return {
        "id": msg.get("id"),
        "started_at": parse_time(msg.get("started_at")),
        "updated_at": parse_time(msg.get("updated_at")),
        "count": count,
        "confidence": confidence,
        "areas": areas,
        "areas_total": areas_total,
        "summary": summary,
    }
