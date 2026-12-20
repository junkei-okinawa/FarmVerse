# river_ble_mpy — River 3 Plus を BLE で読む (MicroPython 検証)

ThinkPad で動いている見張り (River A の残量で Tapo プラグ 1 を入り切りする `farmverse-plug-guard`) を
ESP32-C6 に移せるかを確かめるための検証コード。**本番用ではない。**
本番のファームウェアは Matter に対応させるため ESP-IDF (Rust か C++) で書き直す予定で、
ここで確かめたプロトコルの理解とテストベクターを引き継ぐ。

River 3 Plus の USB は HID と CDC の複合デバイスだが、ESP32-C6 は USB ホストを持たない
(USB Serial/JTAG は固定機能)。そこで USB ではなく **BLE** で読む。BLE なら ThinkPad の USB 読み取り
(NUT) と同時に動かせる。プロトコルは非公式の [rabits/ha-ef-ble](https://github.com/rabits/ha-ef-ble)
(Apache-2.0) を参考にした。移植した範囲は [THIRD_PARTY.md](THIRD_PARTY.md)。

## 構成

| パス | 内容 |
|---|---|
| `device/efproto.py` | プロトコル (CRC、AES-128-CBC、フレーム、パケット、セッション鍵、ログイン、protobuf の一部)。MicroPython と CPython の両方で動く |
| `device/ecdh160.py` | SECP160r1 の ECDH (純 Python、ヤコビアン座標) |
| `device/ef_read_c6.py` | C6 で River に接続・認証し、60 秒間値を表示する試験 (書き込みはしない) |
| `device/scan_ef.py`、`check_features.py`、`bench_ecdh.py` | C6 の BLE スキャン、MicroPython の機能確認、ECDH の正しさと速度 |
| `host/fetch_ha_ef_ble.py` | ha-ef-ble を固定コミットで取得し、鍵テーブル `device/keydata.bin` を取り出す |
| `host/verify_efproto.py`、`verify_ecdh.py` | 移植したコードと ha-ef-ble / python-ecdsa の出力を突き合わせる |
| `host/ef_login.py` | EcoFlow にログインして User ID だけを保存する (パスワードは保存しない) |
| `host/ef_scan.py`、`ef_read.py` | PC (bleak + ha-ef-ble) から River をスキャン・読み取りする |

git 管理外: `device/keydata.bin` (EcoFlow アプリ由来のデータ)、`ecoflow_user_id`、`.ha-ef-ble/`。

## 使い方

```bash
cd power/river_ble_mpy

# 1. ha-ef-ble の取得と鍵テーブルの取り出し
uv run --script host/fetch_ha_ef_ble.py

# 2. 移植したコードの検証 (PC だけで完結)
uv run --script host/verify_efproto.py
uv run --script host/verify_ecdh.py

# 3. User ID の取得 (メールとパスワードを対話で入力。保存するのは User ID だけ)
uv run --script host/ef_login.py

# 4. C6 に MicroPython (ESP32_GENERIC_C6 v1.29.0) を書き込み、aioble とファイルを転送
uvx --from esptool esptool.py --port /dev/cu.usbmodem101 erase_flash
uvx --from esptool esptool.py --port /dev/cu.usbmodem101 --baud 460800 \
    write_flash 0 ESP32_GENERIC_C6-20260824-v1.29.0.bin
uvx mpremote connect /dev/cu.usbmodem101 mip install aioble
uvx mpremote connect /dev/cu.usbmodem101 \
    cp device/efproto.py :efproto.py + cp device/ecdh160.py :ecdh160.py \
    + cp device/keydata.bin :keydata.bin + cp ecoflow_user_id :ecoflow_user_id

# 5. 読み取り試験 (River A = シリアル末尾 5033、River B = 6827。ef_read_c6.py の SN_SUFFIX)
uvx mpremote connect /dev/cu.usbmodem101 run device/ef_read_c6.py
```

## 検証の結果 (2026-12-13〜14)

| 段階 | 内容 | 結果 |
|---|---|---|
| 0 | M4 Max + ha-ef-ble で River A に BLE 接続 | 認証 約 2 秒。残量は NUT (USB) と一致。AC 充電中は `ac_input_power` 約 368W、`plugged_in_ac=True` |
| 1 | C6 に MicroPython を入れ、機能と ECDH を確認 | MD5・SHA・AES-CBC・BLE すべて OK。SECP160r1 の ECDH は **約 355ms／回** (python-ecdsa と一致) |
| 2 | C6 の MicroPython だけで River A に接続・認証して読む | **成功**。接続から認証まで約 3.0 秒、データは約 5 秒ごと。残量は ThinkPad の CSV と一致、太陽光入力も取得 (雨天で 4〜5W) |

移植したコードは、PC 上で ha-ef-ble の実装と 724 件の比較がすべて一致している (`host/verify_efproto.py`)。

## プロトコルの要点 (River 3 Plus、encrypt_type 7)

- GATT: 書き込み `0x0002`、通知 `0x0003` (16 ビットの短い UUID。MicroPython では 128 ビット形と一致しない)
- 認証
  1. 平文の command フレームで公開鍵を交換 (`01 00` + X‖Y 40 バイト)。SECP160r1 の ECDH で共有鍵を作り、
     AES 鍵 = 共有鍵の先頭 16 バイト、IV = MD5(共有鍵)
  2. `02` を送ると、暗号化された srand (16) と seed (2) が返る。セッション鍵 = MD5(鍵テーブルの 16 バイト + srand)。IV はそのまま
  3. 認証状態 (`cmd_set 0x35, cmd_id 0x89`) を送る
  4. ログイン (`0x35, 0x86`)。ペイロードは `MD5(User ID + シリアル番号)` の大文字 16 進。応答 `00` が成功
- AES-CBC は **メッセージごとに同じ IV で新しく始める** (連鎖しない)
- データは `src 0x02, cmd_set 0xFE, cmd_id 0x15` の protobuf (`pr705.DisplayPropertyUpload`)。
  ペイロードは `seq[0]` で XOR されていて、末尾の番兵 `bb bb` も XOR の対象
- 機器はハンドシェイクの平文フレームを繰り返し送ることがある。セッション鍵を得たあとは command フレームを捨てる
- `remaining_time_*` の 5939 は「該当なし」(充電中の放電残り時間など)

## わかっている注意点

- BLE は同時に 1 接続だけ。接続中はスマホアプリが BLE で使えない (Wi-Fi 経由なら使える)
- aioble の通知キューは既定で 1 件。購読後に大きくしないとフレームを取りこぼす
- aioble はサービスの探索中に特性を探せない。サービスを全部集めてから特性を探す
- C6 では `exchange_mtu` が `OSError(120)` になり MTU が既定のまま。それでも 72 バイトの書き込みは通った (原因は未調査)
- 時刻の問い合わせ (`0x35, 0x01, 0x52`) に応答しなくても、データは届いた
- プロトコルは非公式のリバースエンジニアリング。River のファームウェア更新で使えなくなる可能性がある
