# M5Stack Timer Camera (U082) 動作確認用ファームウェア

M5Stack Timer Camera (無印 U082) の実機確認用です。
ピン配置は [M5Stack 公式ドキュメント](https://docs.m5stack.com/en/unit/timercam) に従っています。

## 動作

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
```

## 確認結果 (2026-11-29, M1 Max)

### 動作確認できたもの

- ESP-IDF v5.3.2 は `.embuild/` 方式でビルドできた。`.embuild/` に入ったツールは gcc `esp-13.2.0_20240530`、esp-clang、`idf5.3_py3.13_env`。`LIBCLANG_PATH` は設定していない
- `board-info`: ESP32 rev v3.0、Flash 4MB、MAC `78:21:84:9b:d2:80`
- PSRAM: 8MB を検出し、メモリテスト OK。マップされるのは 4MB (ESP32 の仮想アドレス空間の制約)
- カメラ: SCCB アドレス 0x3C、PID 0x3660 (OV3660)
- 撮影: 800x600 JPEG を 5/5 枚取得 (10–13KB)。SOI/EOI はすべて正常。起動直後の 1 回だけ `cam_hal: NO-SOI` の警告が出る

### 確認できていないもの

- 画像の中身 (露出・ピント)
- LED が実際に光るか (目視していない)
- バッテリー駆動時に BAT_HOLD で電源を保持できるか
- バッテリー電圧の測定 (G38)、BM8563 による起床、待機電流 (公式値は 2µA)
- OV3660 の SCCB ソフトスタンバイ (reg 0x3008)
- グローバル環境の `export.sh` + `~/export-esp.sh` でのビルド。今回は gcc のバージョンチェックで失敗した。ESP-IDF v5.3.2 が要求するのは 13.2 で、export-esp.sh が使わせるのは espup の 14.2
