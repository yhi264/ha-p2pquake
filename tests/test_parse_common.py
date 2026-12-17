from datetime import datetime

from custom_components.p2pquake.parse import JST, parse_time, scale_text


def test_parse_time_jst():
    t = parse_time("2026/11/19 02:22:30.208")
    assert t == datetime(2026, 11, 19, 2, 22, 30, 208000, tzinfo=JST)
    assert parse_time("2026/11/19 02:22:30").second == 30
    assert parse_time(None) is None and parse_time("") is None and parse_time("bad") is None


def test_parse_time_short_fraction():
    assert parse_time("2026/11/19 02:22:30.2").microsecond == 200000


def test_scale_text():
    assert scale_text(45) == "震度5弱" and scale_text(45.0) == "震度5弱"
    assert scale_text(46) == "震度5弱以上（推定）" and scale_text(0) == "震度0"
    assert scale_text(-1) == "不明" and scale_text(None) is None and scale_text(99) is None
