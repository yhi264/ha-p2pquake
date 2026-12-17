"""P2P地震情報 の設定（追加するだけ）・オプション・見る場所（サブエントリー）。"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_AREAS,
    CONF_MAP_HOURS,
    CONF_PREFS,
    CONF_SANDBOX,
    CONF_ZONE,
    DATA_EEW_AREAS,
    DEFAULT_MAP_HOURS,
    DOMAIN,
    SUBENTRY_PLACE,
)
from .eew_areas import eew_pref_names, load_eew_areas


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

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_PLACE: PlaceSubentryFlow}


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


async def async_eew_tables(hass: HomeAssistant) -> tuple[dict[str, list[str]], list[str]]:
    """区域の表と府県予報区の一覧（1 回だけ読んで hass.data にためる）。"""
    cached = hass.data.get(DATA_EEW_AREAS)
    if cached is None:
        areas = await hass.async_add_executor_job(load_eew_areas)
        prefs = await hass.async_add_executor_job(eew_pref_names)
        cached = hass.data[DATA_EEW_AREAS] = (areas, prefs)
    return cached


class PlaceSubentryFlow(ConfigSubentryFlow):
    """見る場所: 名前・ゾーン・対象の細分区域・府県予報区。"""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._form("user", user_input, None)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._form("reconfigure", user_input, self._get_reconfigure_subentry())

    async def _form(self, step_id: str, user_input: dict[str, Any] | None, subentry) -> SubentryFlowResult:
        areas_by_pref, pref_names = await async_eew_tables(self.hass)
        all_areas = [a for p in pref_names for a in areas_by_pref.get(p, [])]
        errors: dict[str, str] = {}
        if user_input is not None:
            if not set(user_input.get(CONF_AREAS, [])) <= set(all_areas):
                errors[CONF_AREAS] = "unknown_area"
            elif not set(user_input.get(CONF_PREFS, [])) <= set(pref_names):
                errors[CONF_PREFS] = "unknown_pref"
            else:
                title = user_input[CONF_NAME]
                data = {
                    CONF_ZONE: user_input[CONF_ZONE],
                    CONF_AREAS: list(user_input.get(CONF_AREAS, [])),
                    CONF_PREFS: list(user_input.get(CONF_PREFS, [])),
                }
                if subentry is None:
                    return self.async_create_entry(title=title, data=data)
                return self.async_update_and_abort(self._get_entry(), subentry, title=title, data=data)
        if user_input is not None:
            current = user_input
        elif subentry is not None:
            current = {CONF_NAME: subentry.title, **subentry.data}
        else:
            current = {CONF_ZONE: "zone.home", CONF_AREAS: [], CONF_PREFS: []}
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=current.get(CONF_NAME, vol.UNDEFINED)): TextSelector(),
                vol.Required(CONF_ZONE, default=current.get(CONF_ZONE)): EntitySelector(
                    EntitySelectorConfig(domain="zone")
                ),
                vol.Optional(CONF_AREAS, default=current.get(CONF_AREAS, [])): SelectSelector(
                    SelectSelectorConfig(options=all_areas, multiple=True, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
                vol.Optional(CONF_PREFS, default=current.get(CONF_PREFS, [])): SelectSelector(
                    SelectSelectorConfig(options=pref_names, multiple=True, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)
