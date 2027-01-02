# XIAO ESP32-C6 DS18B20 温度センサー 設計書

## 概要

XIAO ESP32-C6 で DS18B20 温度センサーを使い、定期的に温度を計測するモジュール。
[xiao_esp32s3_temp_sensor](../../xiao_esp32s3_temp_sensor/docs/design.md) の ESP32-C6 (RISC-V) 移植版。
計測間隔・待機方式・送信先は `cfg.toml` で外部設定できる。

| Phase | 機能 |
|-------|------|
| Phase 1 | 計測温度を USB Serial/JTAG 経由でホスト PC のログに出力 |
| Phase 2 | WiFi (ESP-NOW) 経由で `sensor_data_reciver` サーバーに送信 |

---

## ハードウェア構成

### 対象ボード

**Seeed Studio XIAO ESP32-C6**
- CPU: ESP32-C6 (RISC-V, HP: 160MHz デュアル 32bit RISC-V + LP: 20MHz 32bit RISC-V)
- Flash: 4MB
- USB: USB-C (内蔵 USB Serial/JTAG — UART チップ非搭載)
- 無線: WiFi 6, Bluetooth 5 (LE)

### 電源系構成（量産SMD設計向け）

太陽光発電 + 14500リチウムイオン電池によるバッテリー駆動化を検討中。

#### 使用部品

| 部品 | 型番/仕様 | 資料 |
|------|-----------|------|
| ソーラーパネル | 80×45mm, 5V, 多結晶シリコン | 実機のみ（正式データシートなし） |
| MPPT充電モジュール | SD05CRMA | [reference/SD05CRMA/](../reference/SD05CRMA/) |
| リチウムイオン電池 | 14500（単3型, 3.7V） | セル内蔵の過充放電保護回路あり (**手元の電池には保護回路がない。** 組む前に [電池の再開の条件](../../../docs/4_DeviceBattery/README.md) を満たす) |
| 電池ホルダー | マルツオンライン BH-311-2A | [reference/14500/BH3112A.pdf](../reference/14500/BH3112A.pdf) |
| 入力コネクタ | 1.25mmピッチ 2ピン（MKBKLLJY互換品） | パネル裏面に直接半田付け済み（ケーブルなし） |

#### SD05CRMAの注意点

- 入手したデータシートPDF（ファイル名は `AR3797-SD05CRMA`）は、**中身が Consonance CN3163**（リニア充電IC、eSOP8、入力電流適応型。真のMPPT/スイッチング方式ではない）のデータシートだった。ファイル名(AR3797)と中身(CN3163)が一致していないため、実際にモジュールへ搭載されているICは現物のIC刻印を目視確認して特定すること。
- モジュール裏面のピン配置（[reference/SD05CRMA/mppt.jpg](../reference/SD05CRMA/mppt.jpg)より、シルク印字を確認）: `VI`（ソーラー入力+）/ `G`（GND）/ `B-`（電池-）/ `B+`（電池+）。表面には8ピンSOPのIC、電流設定抵抗`R1`、状態表示LED`OK`（満充電/CV）・`CR`（充電中）を搭載。この構成（8ピンSOP・VIN/GND/BATピン・CHRG/DONE相当のLED）はCN3163の仕様と一致しており、CN3163系である可能性が高い。ただしIC上面の型番刻印までは画像から未確認のため、確定させたい場合は現物をマクロ撮影して型番を読み取ること。
- CN3163はLCSCで在庫あり（[C559031](https://www.lcsc.com/product-detail/C559031.html)）、JLCPCBの部品カタログにも登録済み → 該当ICであれば主基板にベタ付けしてJLCPCBのPCBA（購入+実装）に出せる。応用回路はC1/C2各1uF、RISET抵抗、CHRG/DONE表示用LED（任意）のみとシンプル。
- IC刻印が確認できない場合や、確認したICの入手性が悪い場合は、無理に置き換えず、実績のある完成モジュールをピンヘッダ/端面スルーホールで主基板に手実装する方式（親亀子亀）を維持する。
- 逆接続保護なし・過放電保護はセル側依存という制約は変わらないため、入力コネクタは非対称形状（誤挿入不可）を選定すること。

#### 電源スイッチ（スライドスイッチ）

以下2箇所にSPSTスライドスイッチを追加する:

1. **ソーラーパネル（またはバッテリー）— SD05CRMA間**: 充電経路を物理的に遮断するスイッチ。保管・輸送時や、デバッグ中に誤って充電が始まるのを防ぐ。
2. **バッテリー — XIAO ESP32C6間**: 負荷側のマスター電源スイッチ。ファームウェア側の操作なしにデバイスを完全にOFFにできる（Deep Sleepでもチップ単体は数µA消費するため、長期保管時はこちらで物理的に切る）。

| 項目 | 要件 |
|------|------|
| タイプ | SPST スライドスイッチ |
| 定格電流 | 充電経路側: SD05CRMA最大充電電流(1A)に対し余裕を持たせ1A以上。負荷側: ESP32C6+DS18B20のピーク電流(WiFi送信時数百mA)に対し1A以上 |
| 実装 | THT/SMDどちらでも可（他部品と同様、量産SMD基板であればSMDタイプが望ましいが、手実装THTでも問題ない） |

**候補部品（国内EC購入可）**:

国内EC（秋月電子・マルツオンライン）で1A級のSMDスライドスイッチは見つからなかった（SMDタイプは10mA〜200mA級の小電流品が主流）。スライドスイッチは可動部・グリースを含むため一般的にリフロー非対応（他のSMD部品と一括リフローせず後工程で手実装する）でも実用上問題ないため、THTタイプも候補に含めている。

| 型番 | メーカー | 定格 | 実装 | 価格目安 | 購入先 | 用途 |
|------|---------|------|------|---------|--------|------|
| [M-2013等 Mシリーズ](https://www.furutaka-netsel.co.jp/maker/nkk/slide_m) | NKKスイッチズ | 3A/125VAC・2A/250VAC（DC定格は要データシート確認、低電圧DCなら余裕を見込める） | THT (はんだ端子形) | 数百円 | [モノタロウ](https://www.monotaro.com/s/q-nkk%20%E3%82%B9%E3%83%A9%E3%82%A4%E3%83%89%E3%82%B9%E3%82%A4%E3%83%83%E3%83%81/), [フルタカパーツオンライン](https://www.furutaka-netsel.co.jp/maker/nkk/slide_m) | 充電経路（最大1A）向け第一候補。DC定格をデータシートで要確認 |
| [スライドスイッチ 1回路2接点 基板用](https://akizukidenshi.com/catalog/g/g115707/) | – | 30VDC/0.3A、2.5mmピッチ | THT | 数十円 | [秋月電子](https://akizukidenshi.com/catalog/g/g115707/) | ESP32C6負荷側（定常時数十mA、WiFi送信ピーク時のみ300〜400mA程度）向け。ピーク時は定格ギリギリなので余裕を見るなら上記NKK品に統一するのも可 |

充電経路側は必ずDC定格1A以上を確認すること。負荷側はピーク電流に対して定格が近いため、余裕を持たせたい場合は両箇所ともNKK Mシリーズ相当（DC定格確認済みのもの）に統一するのが安全。

#### 電池ホルダー (BH-311-2A) の注意点

リード線タイプ（UL1007 AWG#26, 黒/赤, 150mm）+ ねじ止め穴（ø4.0, ø2.5）のシャーシー取付ホルダーで、**SMD部品ではない**。主基板には直接実装せず、リード線をコネクタ化するかスルーホールパッドへ直接半田付けする。寸法: 57.1×17.2×14.4mm。

**JLCPCBでの購入+実装（PCBA）は不可**: LCSC/JLCPCBの部品カタログには存在しない汎用メカニカル部品で、フライングリード（基板パッドではなくワイヤー端）+ ねじ止めのシャーシー部品のため、自動実装機（ピック&プレース）にそもそも投入できない。JLCPCBは「Extra/Consigned Parts」として持ち込み部品の手実装サービスも提供しているが、この手のフライングリード部品は対応可否を個別に問い合わせる必要があり、費用対効果も低い。2本のリード線を半田付けするだけの単純作業なので、PCBA発注とは切り離して自分で手実装するのが現実的。

**表面実装（基板パッド）タイプの代替候補**（国内EC購入可）:

| 型番 | メーカー | 形式 | 電流定格 | 価格目安 | 購入先 | 備考 |
|------|---------|------|---------|---------|--------|------|
| [1024](https://www.digikey.jp/ja/products/detail/keystone-electronics/1024/2178268) | Keystone | AA/14500用トレイ型ホルダー、SMDタブ端子、極性表示あり | 記載なし（要データシート確認） | ¥954 | [DigiKey Japan](https://www.digikey.jp/ja/products/detail/keystone-electronics/1024/2178268)（在庫0・納期11週）、[マルツオンライン](https://www.marutsu.co.jp/GoodsListNavi.jsp?path=150039&narrow1Cond=Keystone)（Keystone製電池ケース7件） | 完全な樹脂トレイ型。BH-311-2Aに最も近い代替。現状在庫薄なので納期確認要 |
| [BK-57-TR](https://www.digikey.jp/ja/product-highlight/m/mpd/bk-57-aa-smd-battery-contact) | MPD | AA/14500用コンタクトクリップ（ペア） | 記載なし | ¥130 | [DigiKey Japan](https://www.digikey.jp/ja/product-highlight/m/mpd/bk-57-aa-smd-battery-contact)（即納） | 樹脂トレイなし、接点のみ。電池の機械的な固定は別途ハウジング（3Dプリント等）で行う必要がある |

いずれもDigiKey Japan経由（マルツオンラインはDigiKeyの海外在庫品を仲介）。1024は現在庫切れのため、急ぐ場合はBK-57-TR＋自作の電池ホルダー筐体という組み合わせも検討候補。

#### ソーラーパネル出力特性の実測方法 (Voc / Isc)

SD05CRMAの入力電圧範囲（4.4〜6.5V）にパネル出力が収まっているか確認するため、以下の手順で実測する。

**Voc（開放電圧）**
1. パネルをSD05CRMA・負荷から完全に切り離す
2. テスターをDC電圧レンジにし、パネル+/-端子間の電圧を測定
3. 直射日光下・曇天・日陰など複数条件で測定し記録（測定日時・天候も記録）

**Isc（短絡電流）**
1. パネルを負荷から切り離した状態で、テスターを電流レンジ(DCA)にしてパネル+/-端子間を短絡接続する
2. ⚠️ 短絡時間はテスター破損・パネル過熱を避けるため数秒以内に留め、テスターの電流レンジがパネル想定最大電流を上回っていることを事前に確認する
3. 直射日光下での値を記録

| 測定日時 | 天候 | Voc (V) | Isc (mA) | 備考 |
|---------|------|---------|----------|------|
|  |  |  |  |  |

測定値がSD05CRMAの入力仕様（4.4〜6.5V）を満たすか、Iscが設定充電電流（最大1A）に対して十分かを確認する。

---

### DS18B20 配線

```
XIAO ESP32-C6          DS18B20
┌─────────────┐       ┌──────────┐
│ D1 (GPIO1) ─┼──┬────┤ VCC      │  ← 電源制御ピン (計測時のみ HIGH)
│             │  │    │          │
│             │ [1kΩ]  │          │  ← プルアップ (GPIO1 を基準)
│             │  │    │          │
│ D3 (GPIO21)─┼──┴────┤ DATA     │  ← 1-Wire データ (RMT channel0)
│             │       │          │
│ GND ────────┼───────┤ GND      │
└─────────────┘       └──────────┘
```

> **注意**: プルアップ抵抗 (1kΩ) は DATA (GPIO21) と **GPIO1 (電源制御ピン)** の間に接続する。
> 3.3V に接続すると、スリープ前に GPIO1 を LOW にしても DATA 経由でリーク電流が流れ続ける。

### バッテリー電圧計測配線

```
BAT+ ──┬──[R_top 100kΩ]──┬── D0 (GPIO0, ADC1) → XIAO ESP32-C6
       │                  │
      (SD05CRMA           │
       B+ネット)          [R_bottom 100kΩ]
                           │
BAT- ──────────────────────┴── GND
```

14500電池（満充電4.2V）を100kΩ:100kΩで1:1分圧し、ADCピンには最大2.1Vしかかからないようにする
(ESP32-C6 ADCの安全な入力範囲内)。ファームウェア側で読み取った電圧を2倍して実際のバッテリー電圧に
換算する ([BATTERY_VOLTAGE_DIVIDER_RATIO](../src/main.rs) 定数)。

### GPIO 割り当て

| GPIO | XIAO ラベル | 用途 |
|------|------------|------|
| GPIO0 | D0 | バッテリー電圧センス (ADC1, 抵抗分圧後) |
| GPIO1 | D1 | DS18B20 電源制御 (出力) |
| GPIO21 | D3 | DS18B20 1-Wire データ (RMT) |

XIAO ESP32-S3 版 (GPIO2/GPIO4) とは物理ピンラベル (D1 電源 / D3 データ) の慣習は同じだが、
GPIO 番号はボードごとのピンマップに従って読み替えている
([docs/xiao_esp32c6_pin_map_front.png](xiao_esp32c6_pin_map_front.png) 参照)。

---

## ソフトウェアアーキテクチャ

### ディレクトリ構成

```
devices/xiao_esp32c6_temp_sensor/
├── src/main.rs          # メインロジック
├── docs/design.md       # 本設計書
├── Cargo.toml           # 依存関係 / wifi feature 定義
├── .cargo/config.toml   # ESP32-C6 ビルドターゲット設定
├── build.rs             # ESP-IDF ビルドスクリプト
├── rust-toolchain.toml  # Espressif カスタム Rust ツールチェーン
├── sdkconfig.defaults   # ESP-IDF SDK 設定
├── cfg.toml.template    # 設定テンプレート (git 管理)
└── .gitignore           # cfg.toml を除外
```

### 実行フロー

```
main()
  │
  ├─ esp_idf_svc::sys::link_patches()
  ├─ EspLogger::initialize_default()
  │
  ├─ [wifi feature] init_esp_now()
  │     ├─ WiFi STA モード起動 (AP 接続なし / ESP-NOW 用)
  │     ├─ ESP-NOW 初期化
  │     └─ ピア登録 (receiver_mac)
  │
  ├─ TempSensor::new(GPIO1, GPIO21, rmt.channel0)
  │
  └─ loop
        ├─ sensor.read_temperature()
        │     ├─ GPIO1 HIGH (電源 ON, 500ms 待機)
        │     ├─ 1-Wire デバイス検索 (family code 0x28)
        │     ├─ CONVERT TEMP コマンド送信 (800ms 待機)
        │     ├─ READ SCRATCHPAD でデータ取得
        │     ├─ GPIO1 LOW (電源 OFF)
        │     └─ 生データ → ℃ 変換 (raw / 16.0)
        │
        ├─ info!("Temperature: {:.2}°C")
        │
        ├─ read_battery_voltage_percent()
        │     ├─ ADC1 + GPIO0 で分圧後電圧を10回サンプリング (10ms間隔)
        │     ├─ 平均値 × BATTERY_VOLTAGE_DIVIDER_RATIO(2.0) → 実バッテリー電圧
        │     └─ battery_voltage_min_mv〜max_mv からパーセンテージ算出 (失敗時 255)
        │
        ├─ [wifi feature] send_temperature()
        │     ├─ HASH フレーム送信 (type=1)
        │     └─ EOF フレーム送信 (type=3)
        │
        └─ sleep_or_delay(measure_interval_s)
              ├─ use_deep_sleep=false: FreeRtos::delay_ms()
              └─ use_deep_sleep=true : esp_deep_sleep() → リセット
```

### 待機方式の比較

| 方式 | `use_deep_sleep` | 消費電力 | USB モニタ | 備考 |
|------|-----------------|---------|-----------|------|
| FreeRTOS delay | `false` (デフォルト) | 高 | 継続可 | 開発・デバッグ向け |
| Deep Sleep | `true` | 低 (チップ単体は数µA級、実測は未計測) | 切断される | 本番・電池駆動向け |

> **Deep Sleep 時の注意**:
> `esp_deep_sleep()` 後はデバイスがリセットされ `main()` から再実行される。
> WiFi (ESP-NOW) も毎回初期化が必要となる。`wifi` feature 使用時も問題なく動作する。

---

## 設定リファレンス (`cfg.toml`)

`cfg.toml.template` を `cfg.toml` にコピーして編集する。
`cfg.toml` が存在しない場合、または項目が未定義の場合はデフォルト値を使用。

```toml
[xiao-esp32c6-get-temperature]
measure_interval_s = 600      # 計測間隔 (秒) / デフォルト: 600 (10分)
use_deep_sleep = false        # Deep Sleep 使用 / デフォルト: false
receiver_mac = "11:22:33:44:55:66"  # ESP-NOW 送信先 MAC (wifi feature 時のみ)
battery_voltage_min_mv = 3000 # バッテリー電圧下限 (mV, 0%相当)
battery_voltage_max_mv = 4200 # バッテリー電圧上限 (mV, 100%相当)
```

| 項目 | 型 | デフォルト | 説明 |
|------|----|----------|------|
| `measure_interval_s` | u32 | `600` | 計測間隔 (秒) |
| `use_deep_sleep` | bool | `false` | Deep Sleep 使用フラグ |
| `receiver_mac` | str | `"11:22:33:44:55:66"` | ESP-NOW 送信先 MAC |
| `battery_voltage_min_mv` | u16 | `3000` | バッテリー電圧下限 (mV, 0%相当、放電カットオフの目安) |
| `battery_voltage_max_mv` | u16 | `4200` | バッテリー電圧上限 (mV, 100%相当、14500満充電時) |

---

## ビルド・フラッシュ手順

### 前提条件

```bash
# Espressif Rust ツールチェーンのインストール
espup install

# ツールチェーン有効化
source ~/export-esp.sh  # または ~/.config/espup/export-esp.sh

# espflash のインストール
cargo install espflash
```

### Phase 1 (ログのみ)

```bash
cd devices/xiao_esp32c6_temp_sensor

# フラッシュ & モニタ起動
cargo run

# または release ビルド
cargo run --release
```

### Phase 2 (ESP-NOW 送信)

```bash
cd devices/xiao_esp32c6_temp_sensor

# 1. cfg.toml を作成
cp cfg.toml.template cfg.toml

# 2. cfg.toml を編集: receiver_mac を設定
#    ゲートウェイデバイス (sensor_data_reciver 側) の MAC を確認して記入

# 3. フラッシュ & モニタ
cargo run --features wifi
```

---

## Phase 2: ESP-NOW プロトコル仕様

### アーキテクチャ概要

```
XIAO ESP32-C6        XIAO ESP32-C3 (usb_cdc_receiver)      PC (sensor_data_reciver)
     │                          │                                      │
     │── ESP-NOW (生テキスト) ──>│                                      │
     │                          │── USB CDC (バイナリフレーム) ────────>│
     │                          │   [START][MAC][TYPE][SEQ][LEN]       │
     │                          │   [DATA][CHECKSUM][END]              │
     │                          │                                      │ InfluxDB 書き込み
```

**ESP-NOW ペイロードは生テキスト**で送信する。バイナリフレームへのラップは
ESP32-C3 (`usb_cdc_receiver`) が USB CDC 送信時に自動的に行う。

ESP32-C3 の `detect_frame_type` は ESP-NOW ペイロードの先頭テキストで種別を判定:
- `"HASH:"` で始まる → Hash フレームとして中継
- `"EOF!"` (4 バイト) → Eof フレームとして中継
- その他 → Data フレームとして中継 (温度センサでは使用しない)

### 温度送信シーケンス

```
XIAO ESP32-C6          ESP32-C3 (usb_cdc_receiver)   sensor_data_reciver
    │                           │                            │
    │── ESP-NOW ──────────────>│                            │
    │  "HASH:000...0,VOLT:87,  │                            │
    │   TEMP:25.5,TDS_VOLT:    │                            │
    │   -999.0,..."            │── USB CDC フレーム ────────>│
    │                           │  (バイナリラップ済み)       │
    │  (50ms 待機)              │                            │
    │                           │                            │
    │── ESP-NOW ──────────────>│                            │
    │  "EOF!" (4バイト)         │── USB CDC フレーム ────────>│
    │                           │                            │ InfluxDB に temperature 書き込み
```

### HASH ペイロード仕様

| フィールド | 値 | 説明 |
|-----------|-----|------|
| `HASH:` | 64桁ゼロ | 画像なし (ダミーハッシュ) |
| `VOLT:` | `0`〜`100` | バッテリー電圧パーセンテージ (GPIO0 ADC1 実測値、`battery_voltage_min_mv`〜`max_mv` から算出)。`255` は ADC 測定失敗のセンチネル値 (サーバー側で無効値として扱われる) |
| `TEMP:` | `25.5` (小数1桁) | 温度 (℃) |
| `TDS_VOLT:` | `-999.0` | TDS センサなしのセンチネル値 (サーバー側で None として扱われ InfluxDB には書き込まれない) |

### ESP-NOW ペイロードサイズ検証

```
HASH ペイロード: ~128 バイト  ← ESP-NOW 上限 250 バイト以内 ✓
EOF ペイロード:    4 バイト   ← ESP-NOW 上限 250 バイト以内 ✓
```

### USB CDC フレーム構造 (ESP32-C3 が付与)

ESP32-C3 が USB CDC 送信時に付与するバイナリフレームの参考情報:

```
[START(4B)][MAC(6B)][TYPE(1B)][SEQ(4B LE)][LEN(4B LE)][DATA][CHECKSUM(4B LE)][END(4B)]
```

| フィールド | 値 |
|-----------|-----|
| START_MARKER | `0xFA 0xCE 0xAA 0xBB` |
| MAC | ESP-NOW 送信元 MAC (ESP32-C6 の STA MAC) |
| TYPE | 1=HASH, 3=EOF |
| DATA | ESP-NOW ペイロード (生テキスト) |

---

## 関連ファイル

| ファイル | 役割 |
|---------|------|
| [esp-temp-sensor (GitHub)](https://github.com/junkei-okinawa/esp-temp-sensor) | DS18B20 ライブラリ本体 |
| `devices/xiao_esp32s3_sense/src/communication/esp_now/sender.rs` | ESP-NOW 送信実装 (参照実装) |
| `devices/xiao_esp32s3_sense/src/communication/network_manager.rs` | WiFi 初期化パターン (参照実装) |
| `server/sensor_data_reciver/protocol/frame_parser.py` | サーバー側フレームパーサー |
| [xiao_esp32s3_temp_sensor/docs/design.md](../../xiao_esp32s3_temp_sensor/docs/design.md) | ESP32-S3 版設計書 (本ドキュメントの元) |
