# power — FarmVerse 電源システム

ソーラーパネル 2 枚と EcoFlow River 3 Plus 2 台 (A: 主、B: 副) で FarmVerse サーバー (ThinkPad) を動かすための
監視・制御。パネルは 1 枚ずつ A・B に直結する。設計は [docs/3_PowerSystem/01_電源システム設計.md](../docs/3_PowerSystem/01_電源システム設計.md)。

## 構成 (予定)

| ディレクトリ | 内容 |
|---|---|
| `manager/` | ThinkPad 上の常駐プログラム。ポタ電 A / B の残量・ソーラー入力を見て、スマートプラグ (系統からの A の充電) と ThinkPad の充電上限を制御する |
| [`river_ble_mpy/`](river_ble_mpy/README.md) | 検証用。ESP32-C6 (MicroPython) から River 3 Plus を BLE で読む。見張りを ThinkPad から ESP32-C6 に移せるかを確かめるため |

ポタ電の電力値の収集 (`deploy/host/farmverse-river3`) と NUT の設定は、サーバー構築側 (`deploy/host/`) にある。

パネルを SSR で A / B に切り替える配線ボックス (`relay_firmware/`・`hardware/`) は、2026-11-29 にパネルを足して直結する構成に変えたため作らない (設計書の §4)。
