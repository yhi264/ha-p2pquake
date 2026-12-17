"""翻訳キーが hassfest の決まり（[a-z0-9-_]+、端に - と _ を置かない）に合うこと。"""

import json
import pathlib
import re

BASE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "p2pquake"
KEY = re.compile(r"^[a-z0-9]([a-z0-9_-]*[a-z0-9])?$")


def _bad_keys(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            # placeholders inside strings are values, not keys; every dict key is a translation key
            if not KEY.match(k) and path.split(".")[-1] not in ("data", "data_description", "menu_options"):
                yield f"{path}.{k}"
            yield from _bad_keys(v, f"{path}.{k}")


def test_state_keys_are_valid():
    for name in ("strings.json", "translations/en.json", "translations/ja.json"):
        data = json.loads((BASE / name).read_text(encoding="utf-8"))
        bad = [k for k in _bad_keys(data.get("entity", {}), "entity")]
        assert bad == [], (name, bad)
