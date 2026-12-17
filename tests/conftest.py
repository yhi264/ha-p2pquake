"""p2pquake の試験の共通 fixture。"""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

FIXTURES = ROOT / "tests" / "fixtures" / "raw-2026-12-09"


def load_fixture(name: str):
    """取得済みの実データを読む。"""
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """HA の設定ディレクトリを一時ディレクトリに（tests/testing_config を汚さない）。"""
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """全試験でカスタム統合を有効化。"""
    yield


class FakeClient:
    """P2PQuakeClient の代わり。run() は止められるまで待つだけ。"""

    instances: list["FakeClient"] = []
    running = 0

    def __init__(self, session, ws_url, history_url, on_message, on_status, on_backfill, tsunami_url=None):
        self.ws_url = ws_url
        self.tsunami_url = tsunami_url
        self.history_url = history_url
        self.on_message = on_message
        self.on_status = on_status
        self.cancelled = False
        FakeClient.instances.append(self)

    async def run(self):
        import asyncio

        FakeClient.running += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        finally:
            FakeClient.running -= 1


@pytest.fixture
def fake_client():
    """統合の受信を偽物に差し替える。"""
    from unittest.mock import patch

    FakeClient.instances = []
    FakeClient.running = 0
    with patch("custom_components.p2pquake.P2PQuakeClient", FakeClient):
        yield FakeClient


@pytest.fixture
async def setup_entry(hass, fake_client):
    """統合を 1 件セットアップして entry を返す。"""
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.p2pquake.const import DOMAIN

    entry = MockConfigEntry(domain=DOMAIN, data={}, title="P2P地震情報")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
