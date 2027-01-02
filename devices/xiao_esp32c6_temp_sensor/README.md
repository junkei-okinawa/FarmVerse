# XIAO ESP32-C6 温度センサー (DS18B20)

> **電池をつなぐ前に:** 屋外の電池の機体は止めている。[電池の再開の条件](../../docs/4_DeviceBattery/README.md) を満たすまで、電池も充電元もつながない。

XIAO ESP32-C6 + DS18B20 で 10 分ごとに温度を計測し、ESP-NOW で `usb_cdc_receiver` ゲートウェイに送信するモジュールです。
[xiao_esp32s3_temp_sensor](../xiao_esp32s3_temp_sensor/README.md) の ESP32-C6 (RISC-V) 移植版です。

## 目的

- DS18B20 で環境温度をワイヤレス計測する
- Deep Sleep で電力を最小化し、バッテリー駆動期間を最大化する
- ESP-NOW で既存の `sensor_data_reciver` インフラにデータを届ける

## ハードウェア

| 役割 | 製品 / 仕様 |
|------|------------|
| MCU | Seeed Studio XIAO ESP32-C6 |
| 温度センサー | DS18B20 (防水タイプ推奨) |
| プルアップ抵抗 | 1 kΩ (DATA ライン用) |

ピンマップ参照: [docs/xiao_esp32c6_pin_map_front.png](docs/xiao_esp32c6_pin_map_front.png), [docs/xiao_esp32c6_pin_map_back.png](docs/xiao_esp32c6_pin_map_back.png)

## 配線

> **注意**: 1 kΩ プルアップ抵抗は DATA と VCC (GPIO1) の間に接続する。
> スリープ前に GPIO1 を LOW に落とすことで、プルアップ経由の電流リークを防ぐ。

```mermaid
graph LR
    subgraph "XIAO ESP32-C6"
        G1["GPIO1 (D1)<br>電源制御"]
        G21["GPIO21 (D3)<br>1-Wire DATA"]
        GND["GND"]
    end

    subgraph "DS18B20"
        VCC["VCC"]
        DATA["DATA"]
        DS_GND["GND"]
    end

    R["1kΩ"]

    G1 --- VCC
    G1 --- R --- DATA
    G21 --- DATA
    GND --- DS_GND
```

## ファイル構成

```
devices/xiao_esp32c6_temp_sensor/
├── .cargo/
│   └── config.toml        # クロスコンパイルターゲット (riscv32imac-esp-espidf)・
│                          #   リンカ (ldproxy)・ESP-IDF バージョン (v5.3.2) の指定
├── src/
│   ├── lib.rs             # ライブラリルート (pub mod utils)
│   ├── main.rs            # バイナリエントリポイント・WiFi/ESP-NOW 初期化
│   └── utils/             # ハードウェア非依存ロジック（ホストテスト対象）
│       ├── mod.rs
│       ├── mac_utils.rs   # parse_mac + テスト
│       ├── payload.rs     # format_hash_payload + テスト
│       └── recalibration.rs  # needs_recalibration + テスト
├── docs/
│   ├── design.md          # 設計詳細・プロトコル仕様
│   ├── xiao_esp32c6_pin_map_front.png  # ピンマップ (表面)
│   └── xiao_esp32c6_pin_map_back.png   # ピンマップ (裏面)
├── build.rs               # embuild で ESP-IDF ビルド設定を cargo へ出力
├── Cargo.toml             # クレート定義・依存関係
├── cfg.toml.template      # ユーザー設定テンプレート (cfg.toml にコピーして使用)
├── rust-toolchain.toml    # esp ツールチェーン (RISC-V 対応 Rust) を固定
└── sdkconfig.defaults     # ESP-IDF Kconfig のデフォルト値
                           #   (スタックサイズ・ログ出力先・PHY キャリブレーション保存)
```

## ソフトウェア構成

### 主要な機能 (src/main.rs)

| 関数 | 役割 |
|------|------|
| `main()` | 温度計測 → ESP-NOW 送信 → Deep Sleep のサイクル制御 |
| `sleep_or_delay()` | `use_deep_sleep` に応じて Deep Sleep / FreeRTOS delay を切替 |
| `init_esp_now()` | WiFi STA 起動・PHY キャリブレーション管理・ESP-NOW ピア登録 |
| `send_temperature()` | 生テキスト HASH ペイロードと "EOF!" を ESP-NOW 送信 |
| `should_force_recalibrate()` | RTC メモリのサイクルカウンタで再キャリブレーションタイミングを判定 |
| `erase_phy_calibration()` | `esp_phy_erase_cal_data_in_nvs()` で NVS のキャリブレーションデータを消去 |

### ハードウェア非依存コア (src/utils/)

ホスト (macOS/Linux) で単体テストできる純粋関数群。`xiao_esp32s3_temp_sensor` と完全に同一実装。

| 関数 | 役割 |
|------|------|
| `parse_mac(s)` | "XX:XX:XX:XX:XX:XX" → `[u8; 6]` |
| `needs_recalibration(cycle, interval)` | `cycle % interval == 0` で再キャリブレーション判定 |
| `format_hash_payload(temp)` | usb_cdc_receiver 向け HASH テキストペイロード生成 |

## 設定 (cfg.toml)

`cfg.toml.template` を `cfg.toml` にコピーして使用する (`cfg.toml` は .gitignore 済み)。

```toml
[xiao-esp32c6-get-temperature]

# 計測間隔 (秒) デフォルト: 600 = 10分
measure_interval_s = 600

# Deep Sleep: true = 省電力, false = FreeRTOS delay (USB モニタリング可)
use_deep_sleep = false

# WiFi/ESP-NOW 送信有効フラグ (デフォルト: true)
# false にするとコンパイルはされるが WiFi 初期化・送信をスキップ (デバッグ用)
# バイナリから WiFi コードを完全に除外したい場合は --no-default-features でビルドする
# enable_wifi = true

# ESP-NOW 送信先 MAC アドレス
receiver_mac = "11:22:33:44:55:66"

# WiFi チャンネル (0=現在の STA チャンネルを使用 / 1-13=固定)
# ゲートウェイ起動ログ "WiFiチャンネル: Primary: N" で確認して一致させると
# ゲートウェイと同一チャンネルで送信でき、配信ミスを防げる
wifi_channel = 0

# PHY 再キャリブレーション周期 (deep_sleep=true 時のみ有効)
# 0=無効 / N=N サイクルごとに NVS キャリブレーションデータを消去して再キャリブレーション
recalibration_interval = 100
```

## ビルド・書き込み

> **注意 (cargo-espflash のバージョン要件)**:
> `cargo-espflash < 4.0.0` には ESP32-C6 (RISC-V, MMU page size 32KB) 向けの ELF→bin 変換で
> `esp_app_desc_t` セグメントの並び順が壊れるバグがある
> ([esp-rs/espflash#741](https://github.com/esp-rs/espflash/issues/741) で `v4.0.0` にて修正)。
> このバグがあると書き込み後に `E (29) boot_comm: Image requires efuse blk rev >= vXX.XX, but chip is v0.3` /
> `Factory app partition is not bootable` で起動しなくなる。
> `cargo install cargo-espflash --locked` で `4.0.0` 以降 (動作確認は `4.3.0`) を使用すること。

```bash
cd devices/xiao_esp32c6_temp_sensor

# ESP-IDF + Rust ツールチェーンを有効化
. ~/.espressif/esp-idf/v5.3.2/export.sh
. ~/export-esp.sh

# 通常ビルド (WiFi/ESP-NOW 送信あり, デフォルト)
cp cfg.toml.template cfg.toml
# cfg.toml の receiver_mac をゲートウェイ MAC に設定してから:
cargo espflash flash --release --monitor --port <ターゲットポート>

# WiFi なし (ログのみ確認・cfg.toml で enable_wifi = false を設定)
cargo espflash flash --release --monitor --port <ターゲットポート>

# WiFi コードをバイナリから完全除外 (最小バイナリ)
cargo espflash flash --no-default-features --release --monitor --port <ターゲットポート>
```

## テスト

### ホスト単体テスト (ハードウェア不要)

```bash
cd devices/xiao_esp32c6_temp_sensor
cargo test --lib --target <ホストターゲット>
```

> `<ホストターゲット>` は実行環境に合わせて指定する。
> - macOS (Apple Silicon): `aarch64-apple-darwin`
> - macOS (Intel): `x86_64-apple-darwin`
> - Linux (x86_64): `x86_64-unknown-linux-gnu`

カバレッジ対象:

| テストグループ | 内容 |
|--------------|------|
| `parse_mac_*` | 正常変換・区切り文字違い・無効 hex・セグメント数不正 など 9 ケース |
| `recal_*` | 初回/中間/境界サイクル・interval=0 無効化・u32::MAX ラップ など 6 ケース |
| `payload_*` | HASH プレフィックス・64 桁ゼロハッシュ・温度フォーマット・センチネル値 など 9 ケース |

### 実機テスト

1. **起動・WiFi/ESP-NOW 初期化**: ✅ 確認済み。`cargo espflash flash --release` → `monitor` で
   `XIAO ESP32-C6 DS18B20 starting (power=GPIO1, data=GPIO21, ...)` → WiFi STA 起動 → ESP-NOW ピア登録まで正常に動作。
   DS18B20 未配線の状態では `1-wire.device: reset bus failed: no devices found` → 3 回リトライ後に
   `Failed to read temperature: ESP_ERR_NOT_FOUND` が出力され、設計通りエラーハンドリングされる (クラッシュしない)。
2. **DS18B20 接続時の温度計測**: 未確認 (配線後に要確認)
3. **ESP-NOW 送信あり**: 未確認 (`sensor_data_reciver` 側の InfluxDB に温度データが書き込まれることを要確認)
4. **Deep Sleep 動作**: スリープ中の電流を INA226 等で確認 (ESP32-C6 単体の実測値は未計測。[xiao_esp32s3_temp_sensor の電力消費分析](../xiao_esp32s3_temp_sensor/README.md#電力消費分析) を参考値として参照)

---

## ESP-NOW プロトコル

`usb_cdc_receiver` (ESP32-C3 ゲートウェイ) への送信フォーマット:

```
# パケット 1: HASH テキストペイロード (生テキスト, バイナリフレームなし)
HASH:0000...0000,VOLT:100,TEMP:25.3,TDS_VOLT:-999.0,2000/01/01 00:00:00.000

# パケット 2: EOF マーカー
EOF!
```

- `VOLT:100` ― 電圧センサー非搭載のプレースホルダ
- `TDS_VOLT:-999.0` ― TDS センサー非搭載のセンチネル値 (サーバー側で `None` として扱われる)
- `usb_cdc_receiver` の `detect_frame_type` が先頭テキストでフレーム種別を識別し、ESP32-C3 側でバイナリフレームを組み立てて USB CDC 経由でホストに転送する

詳細は [docs/design.md](docs/design.md) を参照。
