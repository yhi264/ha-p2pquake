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

- `sensor.p2p_earthquake_jp` は同じ地震（発生時刻と震源が同じ）の地震情報を重ねます。気象庁の震度速報には震源・M・津波の欄が無く、震源に関する情報には震度が無いので、その電文に無い値は前の値を残します（震源の情報の後に出し直された震度速報で「震源調査中」に戻りません）。発表種類・発表時刻は最新の電文のものです。イベント `p2pquake_message`・地図・地点は電文ごとのままです。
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
- 観測点の多い地震情報（551。各地の震度で、観測点がおよそ 400 を超えるもの）は 32 KB を超えます。HA の recorder はこの大きさのイベントの中身を保存せず（記録されるのは種類と時刻だけ）、ログに `Event data for p2pquake_message exceed maximum size of 32768 bytes` の警告を出します。イベントはそのまま発火するので、自動化には届きます。上限は HA で決まっていて、統合からは変えられません。警告が要らなければ、上の `recorder: exclude` でこのイベントを記録から外してください。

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

## 地点（自宅・実家など）

自宅や実家など、地震の情報を受け取りたい「地点」を何件でも登録でき、地点ごとに次のエンティティができます（地点ごとに 1 つのデバイス）。
使い方（鳴らす・知らせる・照明を点けるなど）は自動化で決めてください。

**足し方:** 設定 → デバイスとサービス → P2P地震情報 → 「地点を追加（自宅・実家など）」。
1. 名前と地図上の位置（ゾーン。震源からの距離をここから測る）を選びます。
2. 緊急地震速報の地域の決め方を選びます。
   - **地域を自動で調べる:** 地図上の位置の緯度・経度を[国土地理院の逆ジオコーダ](https://maps.gsi.go.jp/development/api.html)へ 1 回だけ送って市町村を調べ、その市町村が入る地域を選んだ状態にします。送るのは小数 4 桁（約 10 m）に丸めた緯度・経度で、これを選んだときだけです。統合が動いている間に送ることはありません。調べられたときは「県全体で見る」を空にし、調べた地域だけを選んだ状態にします。調べられなかったときは、追加なら何も選ばず、変更なら今の値のままで次へ進みます。
   - **自分で選ぶ:** 座標はどこにも送りません。
3. 地域（細分区域、例「熊本県熊本」、複数可）を確かめて送信します。県の単位で広く見たいときは「県全体で見る」（府県予報区、例「熊本」）も選べます。地域も県も選ばなければ、距離とイベントだけが作られます。

後から「再設定」で変更、「削除」で取り除けます。

| エンティティ | 状態 | 主な属性 |
|---|---|---|
| 二値センサー「緊急地震速報の対象」 | 選んだ区域を含む緊急地震速報（警報）を受けてから 180 秒、または取消・続報で外れるまで on | `event_id`・`matched`（一致した区域）・`arrival_time`（主要動の到達予測時刻） |
| センサー「予想震度」 | 対象中の報のうち、選んだ区域の予測震度（下限）が最大のもの。`none`・`unknown`・`0`〜`4`・`5_lower`・`5_upper`・`6_lower`・`6_upper`・`7`（画面では「震度5弱」など） | `scale_from`・`scale_to`（数値の段階: 45＝5弱、50＝5強、55＝6弱、60＝6強、70＝7）・`arrival_time`・`kind_code`・`event_id` |
| センサー「震源までの距離」（km） | ゾーンの中心から、最新の緊急地震速報か地震情報の震源まで | `source`（`eew`/`quake`）・`hypocenter`・`magnitude`・`max_scale`・`time`・`event_id` |
| イベント「地震」 | 出来事ごとに発火: `eew`（緊急地震速報の 1 報ごと、地点の地域に関係なく）・`eew_cancel`・`quake`（震源のある地震情報の 1 通ごと） | `in_target`・`scale_from`・`scale_to`・`arrival_time`・`distance_km`・`hypocenter`・`magnitude`・`max_scale`・`issue_type`・`first`（その地震で最初の通か）・`event_id` |

- 緊急地震速報のテスト電文、再起動・再接続時の取り直し、前回の状態では「対象」「予想震度」「イベント」は動きません。
- 震源が仮定震源要素の緊急地震速報では距離を更新しません。緊急地震速報が取り消されたら、距離は直前の地震情報の値に戻ります。
- 1 回の地震で地震情報は 2〜3 通出ます。地震ごとに 1 回だけ動かすには `first` で絞ってください。距離のセンサーの数値のトリガーは「しきい値をまたいだとき」しか動かないので、出来事ごとに動かす自動化はイベントを使ってください。
- ゾーンを消すと距離は「利用不可」になります。
- イベントのエンティティは、読み込み直し（地点の追加・変更、オプションの変更、再起動）で前回の出来事を戻します。そのときに動かないよう、トリガーに `not_from: ["unavailable", "unknown"]` を付けてください（下の例のとおり）。
- 区域の表は気象庁「[緊急地震速報や震度情報で用いる区域の名称](https://www.jma.go.jp/jma/kishou/know/jishin/joho/shindo-name.html)」から作っています（`tools/build_eew_areas.py`）。市町村から地域を引く表は、気象庁防災情報 XML のコード表から作っています（`tools/build_city_areas.py`）。

例（地点の名前を「Home」、言語を英語にしたときの entity_id。実際の entity_id は地点の名前と言語で変わります）:

```yaml
# automation
alias: 予想震度が5弱以上なら通知
triggers:
  - trigger: state
    entity_id: sensor.home_predicted_intensity
    to: ["5_lower", "5_upper", "6_lower", "6_upper", "7"]
actions:
  - action: notify.notify
    data:
      message: >-
        緊急地震速報: 予想震度 {{ states('sensor.home_predicted_intensity') }}
        到達予測 {{ state_attr('sensor.home_predicted_intensity', 'arrival_time') }}
```

```yaml
# automation
alias: 100 km 以内の地震で照明を点ける
triggers:
  - trigger: state
    entity_id: event.home_earthquake
    not_from: ["unavailable", "unknown"]
conditions:
  - condition: template
    value_template: >-
      {{ trigger.to_state.attributes.event_type == 'quake'
         and trigger.to_state.attributes.first
         and (trigger.to_state.attributes.distance_km or 99999) < 100 }}
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
```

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
