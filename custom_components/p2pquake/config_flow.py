"""P2P地震情報 の設定（追加するだけ）とオプション。"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import CONF_MAP_HOURS, CONF_SANDBOX, DEFAULT_MAP_HOURS, DOMAIN


class P2PQuakeConfigFlow(ConfigFlow, domain=DOMAIN):
    """設定項目なし。1 件まで（manifest の single_config_entry）。"""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="P2P地震情報", data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return P2PQuakeOptionsFlow()


class P2PQuakeOptionsFlow(OptionsFlow):
    """接続先（本番/サンドボックス）と地図の表示時間。"""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_SANDBOX, default=opts.get(CONF_SANDBOX, False)): bool,
                vol.Required(CONF_MAP_HOURS, default=opts.get(CONF_MAP_HOURS, DEFAULT_MAP_HOURS)): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=168)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
