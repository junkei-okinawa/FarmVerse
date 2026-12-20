# 第三者のコード

## rabits/ha-ef-ble

- リポジトリ: https://github.com/rabits/ha-ef-ble
- 参照したコミット: `f5455a4a12d3686d3a4d0311920bbee97ecbf9d2` (2026-12-08, v1.3.3)
- ライセンス: Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0)

`device/efproto.py` は、ha-ef-ble の `custom_components/ef_ble/eflib/` にある次のファイルの処理を、
MicroPython で動くように書き直したものです。

| 元のファイル | 移植した処理 |
|---|---|
| `crc.py` | CRC8 (poly 0x07) と CRC16 (CRC-16/ARC) |
| `encryption.py` | `Type7Encryption` (AES-128-CBC, PKCS#7) |
| `encpacket.py`、`frame_assembler.py` | `EncPacket` (0x5A5A のフレーム) の組み立てと分解 |
| `packet.py` | V3 / V19 パケットの組み立てと分解 (XOR、番兵 `bb bb`) |
| `connection.py` | 認証の手順 (ECDH → セッション鍵 → 認証状態 → ログイン)、セッション鍵の生成 |
| `exceptions.py` | 認証の応答コード |
| `devices/river3.py`、`proto/pr705.proto` | River 3 系のデータパケットの判定と、protobuf のフィールド番号 |

主な変更点:

- asyncio・bleak・pycryptodome・protobuf に依存しない形にした (MicroPython の `cryptolib`・`hashlib` を使う)
- River 3 Plus (encrypt_type 7、V3 パケット) に必要な部分だけを残した
- protobuf は、必要なフィールドだけを読む小さな解読器に置き換えた

`device/ecdh160.py` (SECP160r1 の ECDH) は新しく書いたもので、ha-ef-ble のコードは含みません
(ha-ef-ble は python-ecdsa を使っています)。

`host/` のスクリプトは、取得した ha-ef-ble (`.ha-ef-ble/`、git 管理外) の eflib を import して使います。

鍵テーブル (`keydata.py` の `_data`) はこのリポジトリに含めません。
`host/fetch_ha_ef_ble.py` で、上記のコミットから取り出して使います。

## python-kasa (プロトコルの参考のみ)

- リポジトリ: https://github.com/python-kasa/python-kasa
- 参照した版: 0.13.0 (ThinkPad の `farmverse-plug-guard` が使っている版)
- ライセンス: GPL-3.0-or-later

`device/tapo_klap.py` (Tapo の KLAP v2 クライアント) は、python-kasa の
`kasa/transports/klaptransport.py` (`KlapTransportV2`、`KlapEncryptionSession`) を読んで
プロトコルの手順 (認証ハッシュ、handshake1 / handshake2、鍵・IV・署名の導出、seq の扱い) を確認し、
MicroPython 向けに新しく書いたものです。python-kasa のコードの複製は含みません。
`host/verify_tapo_klap.py` は、python-kasa を import して計算結果を突き合わせます (python-kasa は同梱しません)。
