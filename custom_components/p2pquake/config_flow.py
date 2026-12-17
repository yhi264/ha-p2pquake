"""P2P地震情報 の設定（追加するだけ）・オプション・見る場所（サブエントリー）。"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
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
    DATA_CITY_AREAS,
    DATA_EEW_AREAS,
    DEFAULT_MAP_HOURS,
    DOMAIN,
    SUBENTRY_PLACE,
)
from .eew_areas import eew_pref_names, load_city_areas, load_city_names, load_eew_areas
from .geocode import LookupFailed, async_lookup_areas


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


async def async_city_table(hass: HomeAssistant) -> tuple[dict[str, list[str]], dict[str, str]]:
    """市町村コード → 細分区域の表と市町村名（1 回だけ読む）。"""
    cached = hass.data.get(DATA_CITY_AREAS)
    if cached is None:
        areas = await hass.async_add_executor_job(load_city_areas)
        names = await hass.async_add_executor_job(load_city_names)
        cached = hass.data[DATA_CITY_AREAS] = (areas, names)
    return cached


def _lookup_text(hass: HomeAssistant, city: str, code: str, areas: list[str]) -> str:
    joined = "、".join(areas)
    if (hass.config.language or "").startswith("ja"):
        return f"自動で調べた結果: {city}（{code}）→ {joined} を選びました。違っていたら直してください。"
    return f"Looked up: {city} ({code}) → {joined}. Change it if this is wrong."


class PlaceSubentryFlow(ConfigSubentryFlow):
    """地点: 名前・地図上の位置（ゾーン）→ 地域の決め方（自動／手選び）→ 緊急地震速報の地域。"""

    def __init__(self) -> None:
        self._name = ""
        self._zone = ""
        self._areas: list[str] = []
        self._prefs: list[str] = []
        self._result = ""
        self._errors: dict[str, str] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._place_step("user", user_input, None)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._place_step("reconfigure", user_input, self._get_reconfigure_subentry())

    async def _place_step(self, step_id: str, user_input: dict[str, Any] | None, subentry) -> SubentryFlowResult:
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            self._zone = user_input[CONF_ZONE]
            if subentry is not None:
                self._areas = list(subentry.data.get(CONF_AREAS, []))
                self._prefs = list(subentry.data.get(CONF_PREFS, []))
            return await self.async_step_area_method()
        name = subentry.title if subentry is not None else vol.UNDEFINED
        zone = subentry.data.get(CONF_ZONE) if subentry is not None else "zone.home"
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=name): TextSelector(),
                vol.Required(CONF_ZONE, default=zone): EntitySelector(EntitySelectorConfig(domain="zone")),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema)

    async def async_step_area_method(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_show_menu(step_id="area_method", menu_options=["area_auto", "area_manual"])

    async def async_step_area_auto(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """押したときだけ、ゾーンの緯度・経度を国土地理院へ送って地域を引く。"""
        self._result = ""
        self._errors = {}
        zone = self.hass.states.get(self._zone)
        lat = zone.attributes.get("latitude") if zone else None
        lon = zone.attributes.get("longitude") if zone else None
        if lat is None or lon is None:
            self._errors = {"base": "lookup_no_zone"}
            return await self.async_step_areas()
        city_areas, city_names = await async_city_table(self.hass)
        try:
            code, areas = await async_lookup_areas(async_get_clientsession(self.hass), lat, lon, city_areas)
        except LookupFailed as err:
            self._errors = {"base": f"lookup_{err.reason}"}
        else:
            # The looked-up area replaces both choices (an old prefecture must not linger)
            self._areas = areas
            self._prefs = []
            self._result = _lookup_text(self.hass, city_names.get(code, code), code, areas)
        return await self.async_step_areas()

    async def async_step_area_manual(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._result = ""
        self._errors = {}
        return await self.async_step_areas()

    async def async_step_areas(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        areas_by_pref, pref_names = await async_eew_tables(self.hass)
        all_areas = [a for p in pref_names for a in areas_by_pref.get(p, [])]
        errors = dict(self._errors)
        self._errors = {}
        if user_input is not None:
            areas = list(user_input.get(CONF_AREAS, []))
            prefs = list(user_input.get(CONF_PREFS, []))
            if not set(areas) <= set(all_areas):
                errors = {CONF_AREAS: "unknown_area"}
            elif not set(prefs) <= set(pref_names):
                errors = {CONF_PREFS: "unknown_pref"}
            else:
                data = {CONF_ZONE: self._zone, CONF_AREAS: areas, CONF_PREFS: prefs}
                if self.source == SOURCE_RECONFIGURE:
                    return self.async_update_and_abort(
                        self._get_entry(), self._get_reconfigure_subentry(), title=self._name, data=data
                    )
                return self.async_create_entry(title=self._name, data=data)
            self._areas, self._prefs = areas, prefs
        schema = vol.Schema(
            {
                vol.Optional(CONF_AREAS, default=self._areas): SelectSelector(
                    SelectSelectorConfig(options=all_areas, multiple=True, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
                vol.Optional(CONF_PREFS, default=self._prefs): SelectSelector(
                    SelectSelectorConfig(options=pref_names, multiple=True, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
            }
        )
        return self.async_show_form(
            step_id="areas",
            data_schema=schema,
            errors=errors,
            description_placeholders={"result": self._result},
        )
