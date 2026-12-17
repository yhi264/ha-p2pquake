"""README の「見る場所」の自動化の例が、HA の自動化として正しいこと。"""

import pathlib
import re

import yaml
from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.setup import async_setup_component

README = pathlib.Path(__file__).resolve().parents[1] / "README.md"


def place_examples() -> list[dict]:
    text = README.read_text(encoding="utf-8")
    section = text.split("## 見る場所", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```yaml\n(# automation\n.*?)```", section, re.S)
    return [yaml.safe_load(b) for b in blocks]


async def test_place_examples_are_valid_automations(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    examples = place_examples()
    assert len(examples) == 2
    for conf in examples:
        result = await async_validate_config_item(hass, "x", conf)
        assert result is not None and result.validation_error is None, result.validation_error


def test_event_example_ignores_restore():
    """イベントのエンティティは読み込み直しで前回の状態を戻す。例のトリガーはそれで動かないこと。"""
    (event_example,) = [c for c in place_examples() if c["triggers"][0]["entity_id"].startswith("event.")]
    assert event_example["triggers"][0]["not_from"] == ["unavailable", "unknown"]
