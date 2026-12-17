# P2P地震情報 for Home Assistant（p2pquake）

[![Tests](https://github.com/yhi264/ha-p2pquake/actions/workflows/tests.yml/badge.svg)](https://github.com/yhi264/ha-p2pquake/actions/workflows/tests.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[P2P地震情報](https://www.p2pquake.net/) の [JSON API v2 / WebSocket API](https://www.p2pquake.net/develop/json_api_v2/) を受けて、
地震情報・津波予報・緊急地震速報（警報）などを Home Assistant のエンティティ・イベント・地図に出すカスタム統合です。

> **注意:** P2P地震情報 は、緊急地震速報の内容と配信品質を保証しておらず、警報としての利用を勧めていません。
> 命を守る一次の手段は、携帯の緊急速報・テレビ・ラジオです。この統合は、家の中で気付きやすくするための補助として使ってください。
> また、P2P地震情報 が配信する緊急地震速報は **警報だけ** で、予報は含みません。

## 導入

HA 2026.1 以降が必要です。外部のライブラリは使いません（HA 本体の aiohttp で WebSocket に接続します）。

### HACS

1. HACS → 右上のメニュー → カスタムリポジトリ に `https://github.com/yhi264/ha-p2pquake` を種類「Integration」で追加します。
2. 「P2P地震情報」をダウンロードし、HA を再起動します。

### 手動

1. このリポジトリの `custom_components/p2pquake` を HA の `/config/custom_components/` に置き、HA を再起動します。

### 設定

設定 → デバイスとサービス → 統合を追加 → 「P2P地震情報」。設定項目はありません（1 件まで）。

## エンティティ

| entity_id | 状態 | 主な属性 |
|---|---|---|
| `sensor.p2p_earthquake_jp` | 要約（例「震度3 岩手県沖 M4.0」「震度5弱 震源調査中」「遠地 チリ中部沿岸 M8.0」） | 発表種類・発生時刻・震央・緯度経度・深さ・M・最大震度・津波の有無・観測点（震度の大きい順に 100 件）・都道府県ごとの最大震度 |
| `sensor.p2p_tsunami_jp` | `none` / `undetermined` / `watch` / `warning` / `major_warning`（表示はなし／種類不明／津波注意報／津波警報／大津波警報） | 予報区の一覧（種類・直ちに来襲か・第1波の到達予想時刻・予想の高さ） |
| `binary_sensor.p2p_tsunami_active` | 津波予報が出ていれば on | `level` |
| `sensor.p2p_eew_jp` | 要約（例「緊急地震速報（警報） 熊本県天草・芦北地方 第1報」、取消は「緊急地震速報 取消」） | event_id・情報番号・仮定震源要素か・震央・M・深さ・対象地域（府県予報区・地域・予測震度・主要動の到達予測時刻）・`prefs`（府県予報区の一覧） |
| `binary_sensor.p2p_eew_active` | 緊急地震速報（警報）を受けてから 180 秒、または取消まで on | `event_id`・`prefs` |
| `sensor.p2p_eew_detection` | 緊急地震速報の発表を検出した時刻（554） | `type` |
| `sensor.p2p_userquake_evaluation` | 地震感知情報の解析結果（例「12件 信頼度 0.97」） | 地域ごとの信頼度（地域名つき） |
| `sensor.p2p_connection_status_sensor` | `connected` / `disconnected` | `last_received`・`endpoint` |

- 状態の値（津波の `watch` など）は自動化で比べる値です。画面には日本語で出ます。
- 緊急地震速報が仮定震源要素（`assumed_hypocenter: true`）のとき、M と深さは仮の値なので `None` にしています。地図の名前は「EEW 〇〇 仮定震源」になります。
- v0.5 から上げたときは、v0.5 が残した状態（「津波情報」など）は戻さず、次の電文か取り直しで埋まるまで `unknown` になります。
- 履歴は HA の標準（履歴・ログブック）に残ります。
- HA を再起動したとき、また接続が切れて戻ったときは、P2P の履歴 API（と気象庁の津波予報の最新 1 件）から取り直して、エンティティと地図を最新にします。古い電文で状態が戻ることはありません。
- 状態の属性 `endpoint` は受信先（`production` / `sandbox`）です。前回の状態は同じ受信先のものだけ戻します（サンドボックスで試したあと本番に戻しても、試験の警報は残りません）。
- 555（ピアの分布）を含むすべての電文がイベントになるので、recorder の events は 1 日に約 1.4 MB 増えます。要らなければ `recorder: exclude: event_types: [p2pquake_message]` で外してください。

## イベント `p2pquake_message`

WebSocket で受けたすべての電文（551・552・554・555・556・561・9611）を、受け取った JSON のまま `p2pquake_message` として流します。

- 取り直した電文（再起動・再接続時）はイベントになりません。古い緊急地震速報で自動化が動くのを避けるためです。
- 緊急地震速報のテスト電文（`test: true`）はイベントにだけ流れ、エンティティは変わりません。
- 同じ要約が続いても属性は更新されますが、状態の変化だけをトリガーにすると取りこぼします。出来事ごとに動かしたい自動化はこのイベントを使ってください。

```yaml
trigger:
  - platform: event
    event_type: p2pquake_message
    event_data:
      code: 556
condition:
  - "{{ not trigger.event.data.cancelled and not trigger.event.data.get('test', false) }}"
  - "{{ trigger.event.data.areas | selectattr('pref', 'eq', '熊本') | list | count > 0 }}"
```

## 地図

地震情報と緊急地震速報の震源を `geo_location`（source `p2pquake`）で出します。地図カードの例:

```yaml
type: map
geo_location_sources:
  - p2pquake
hours_to_show: 24
```

点は受け取ってから 24 時間で消えます（オプションで 1〜168 時間）。震度速報（震源が無い）は点になりません。

## オプション

- **サンドボックスに接続する:** P2P の試験用の配信（2023 年の電文を約 30 秒ごと、10 分で切断）に切り替えます。動作確認用です。
- **地図に震源を表示する時間:** 既定 24 時間。

## 開発

```sh
uv venv --python 3.14 .venv
uv pip install -p .venv -r requirements-test.txt
.venv/bin/pytest -q
```

試験は `tests/fixtures/raw-2026-12-09/` の実データ（2026-12-09 に取得した P2P の履歴・気象庁の津波予報・サンドボックスの電文）を使います。

## 出典・ライセンス

- この統合: MIT License（`LICENSE`）。P2P地震情報 の公式のものではありません。
- データ: [P2P地震情報](https://www.p2pquake.net/)（[二次利用について](https://www.p2pquake.net/secondary_use/)）
- `epsp-area.csv`: [p2pquake/epsp-specifications](https://github.com/p2pquake/epsp-specifications)（MIT、`NOTICE` を参照）
