# M5Stack Timer Camera (U082) 動作確認用ファームウェア

M5Stack Timer Camera (無印 U082) の実機確認用です。
ピン配置は [M5Stack 公式ドキュメント](https://docs.m5stack.com/en/unit/timercam) に従っています。

| バイナリ | 用途 |
|---|---|
| `timer_camera_bringup` | 起動・カメラ・撮影の確認。1 枚を base64 でシリアル出力 |
| `camera_stream` | ピント調整。Wi-Fi 接続し、ブラウザで MJPEG を見ながら解像度・画質を変更 |

ボード初期化 (BAT_HOLD, LED, PSRAM, カメラ) は `src/lib.rs` に共通化している。

## timer_camera_bringup の動作

1. BAT_HOLD (G33) を HIGH にする (バッテリー駆動時の電源保持)
2. LED (G2) を 3 回点滅させる
3. PSRAM 容量をログに出す
4. カメラを初期化し、センサー PID をログに出す
5. SVGA で 5 枚撮影し、サイズと JPEG の SOI/EOI マーカーをログに出す
6. 1 秒周期で LED を点滅させ続ける

## ハードウェア (公式ドキュメントより)

| 項目 | 内容 |
|---|---|
| SoC | ESP32-D0WDQ6-V3 |
| Flash / PSRAM | 4MB / 8MB Quad |
| カメラ | OV3660 |
| カメラピン | Unit Cam (`devices/m5stack_unit_cam`) と同一 |
| LED | G2 |
| BAT_HOLD | G33 |
| バッテリー ADC | G38 |
| RTC | BM8563 (SDA=G12, SCL=G14) |

## ビルド・書き込み

`devices/xiao_esp32s3_sense/README.md` の手順と同じく、ESP-IDF の `export.sh` は読み込みません。
esp-idf-sys が ESP-IDF v5.3.2 とツール一式をプロジェクト内の `.embuild/` に用意します。

```bash
# Python は Homebrew の python@3.13 を使う (miniconda は使わない)
export PATH="/opt/homebrew/opt/python@3.13/libexec/bin:$PATH"
unset IDF_PATH

# Cargo.lock は gitignore 対象。新規に依存を解決すると rustc 1.88 以上を要求する
# クレートが入るため、Unit Cam の Cargo.lock を流用する
cp ../m5stack_unit_cam/Cargo.lock .

cargo build --release
espflash flash --port /dev/cu.usbserial-XXXX --monitor \
  target/xtensa-esp32-espidf/release/timer_camera_bringup

# シリアルログから JPEG を取り出す
python3 tools/dump_jpeg.py <シリアルログ> capture.jpg
```

## camera_stream (ピント調整)

1. `cp cfg.toml.template cfg.toml` で Wi-Fi の SSID / パスワード (2.4GHz) を書く。`cfg.toml` は `.gitignore` 対象
2. `cargo build --release --bin camera_stream` で書き込み、シリアルに出る `http://<IP>/` をブラウザで開く
3. 細かい模様のある被写体に向けて固定し、解像度 (UXGA/QXGA) と画質を固定してレンズを回す
   - 同じ設定ならピントが合うほど JPEG が大きくなる。画面の「最大」が更新される位置がピントの合う位置
4. ポート 80: 操作画面 `/`, `/status`, `/control?var=framesize|quality&val=N`, `/capture`。ポート 81: `/stream`
   - esp_http_server は 1 サーバー 1 タスクのため、配信中も操作できるようサーバーを 2 つに分けている

## 確認結果 (2026-11-29, M1 Max)

### 動作確認できたもの

共通:

- ESP-IDF v5.3.2 は `.embuild/` 方式でビルドできた。`.embuild/` に入ったツールは gcc `esp-13.2.0_20240530`、esp-clang、`idf5.3_py3.13_env`。`LIBCLANG_PATH` は設定していない
- `camera_stream` は非公開 SSID (2.4GHz, WPA2) に接続できた
- 解像度の切り替え (QXGA / UXGA / SVGA) は 1 号機で確認した

台ごと:

| 項目 | 1 号機 | 2 号機 |
|---|---|---|
| MAC | `78:21:84:9b:d2:80` | `78:21:84:9b:cb:ec` |
| チップ / Flash | ESP32 rev v3.0 / 4MB | ESP32 rev v3.0 / 4MB |
| PSRAM | 8MB 検出、メモリテスト OK (4MB マップ) | 同左 |
| カメラ | OV3660 (PID 0x3660, SCCB 0x3C) | 同左 |
| bringup 撮影 | SVGA 5/5 枚、SOI/EOI 正常 | 同左 |
| ストリーム (SVGA) | 約 10fps | 4 秒で 31 フレーム |
| 出荷時のピント | ずれていて画像がぼやけた | 同左 |
| ピント調整後 | UXGA・画質 10 で 216KB の鮮明な画像 | SXGA・画質 10 で 162KB の鮮明な画像 |

補足:

- PSRAM が 4MB しかマップされないのは ESP32 の仮想アドレス空間の制約による
- 1 号機では、起動直後の 1 回だけ `cam_hal: NO-SOI` の警告が出た

`power_test` (2 号機, USB 給電・電池なし):

- LED (G2): 起動時の 3 回点滅 → 撮影中の点灯 → 復帰時の点滅の順に光ることを目視で確認した
- OV3660 の SCCB ソフトスタンバイ: 0x3008=0x42 でフレームが止まり (8 秒待っても来ない)、0x02 で 3/3 フレーム戻った。7 回とも成功
- BM8563: 時計は ESP32 の 5.04 秒で 5 秒進んだ。タイマーは 3 秒設定で 1.3〜1.9 秒後に TF が立った (設定値より 1〜2 秒短い)
- GPIO37 (RTC_ALM) は常に LOW だった。R24 で VBAT_IN に引き上げられているため、電池がないと LOW になると推定している。そのため RTC による起床はまだ確認できていない

### 確認できていないもの

- バッテリー駆動時に BAT_HOLD で電源を保持できるか
- バッテリー電圧の測定 (G38)、BM8563 による起床 (電池給電時)、待機電流 (公式値は 2µA)。INA226 での測定手順は `docs/ina226_power_measurement.md`
- OV3660 の SCCB ソフトスタンバイで、電流がどれだけ減るか
- グローバル環境の `export.sh` + `~/export-esp.sh` でのビルド。今回は gcc のバージョンチェックで失敗した。ESP-IDF v5.3.2 が要求するのは 13.2 で、export-esp.sh が使わせるのは espup の 14.2
