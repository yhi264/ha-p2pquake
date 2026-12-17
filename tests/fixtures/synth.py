"""実データの 556 から、続報・取消・テストの電文を作る（試験用）。"""

import copy
import itertools
from datetime import timedelta

from custom_components.p2pquake.parse import parse_time

_counter = itertools.count(1)


def _bump(msg: dict, seconds: int) -> dict:
    t = parse_time(msg["time"]) + timedelta(seconds=seconds)
    msg["time"] = t.strftime("%Y/%m/%d %H:%M:%S.%f")[:-3]
    msg["id"] = f"synth{next(_counter):06d}"
    return msg


def eew_followup(base: dict, serial: int, extra_areas: list[dict]) -> dict:
    """同じ eventId の第 serial 報（地域を足す）。"""
    m = copy.deepcopy(base)
    m["issue"]["serial"] = str(serial)
    m["areas"] = list(m.get("areas", [])) + list(extra_areas)
    return _bump(m, 5 * (serial - 1))


def eew_cancel(base: dict) -> dict:
    """同じ eventId の取消（earthquake と areas なし）。"""
    m = copy.deepcopy(base)
    m["cancelled"] = True
    m.pop("earthquake", None)
    m["areas"] = []
    return _bump(m, 10)


def eew_test(base: dict) -> dict:
    """テスト電文。"""
    m = copy.deepcopy(base)
    m["test"] = True
    return _bump(m, 1)
