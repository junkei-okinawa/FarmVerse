# espnow_test_sender

ESP-NOW の受信経路 (センサー → ドングル → USB → `sensor_data_reciver`) を検証するためのテスト送信プログラム (XIAO ESP32-C6)。

温度センサー (`xiao_esp32c6_temp_sensor`) と同じ `HASH` + `EOF!` フレームを、擬似データで一定間隔に送り続ける。DS18B20 などの配線は不要。

| ログ | 意味 |
|---|---|
| `TX ok=N fail=M` | ドングルが MAC 層で ACK を返した回数 / 返さなかった回数。`fail` が増える場合は、ドングル未起動・チャンネル不一致・距離のいずれか |
| `ESP-NOW RX from ...` | ドングル経由でサーバーから届いたデータ (HASH 受信後のスリープ指示など)。受信アプリが `DRY_RUN=true` の場合、サーバーは返信しない |

擬似データ:

- `TEMP`: `base_temp_c + (連番 % 10) * 0.1`。10 周期のノコギリ波になるので、Grafana 上で検証データと見分けられる
- `VOLT`: 100 → 0 を繰り返す

## 使い方

```bash
cd devices/espnow_test_sender
cp cfg.toml.template cfg.toml      # receiver_mac の既定値は stg ドングル (24:EC:4A:CA:5E:BC)

export IDF_PYTHON_ENV_PATH=$HOME/.espressif/python_env/idf5.3_py3.13_env   # 下記の注意 1
. ~/.espressif/esp-idf/v5.3.2/export.sh
. ~/export-esp.sh
cargo espflash flash --release --monitor --port /dev/cu.usbmodemXXXX
```

注意:

1. macOS で `export.sh` が標準の Python 3.9 を拾うと、存在しない `idf5.3_py3.9_env` を探して失敗する (`IDF_PATH` が空のままになる)。`IDF_PYTHON_ENV_PATH` で既存の環境を指定する。
2. `IDF_PATH` が空のままビルドすると、esp-idf-sys がプロジェクト内の `.embuild/` に ESP-IDF を別途ダウンロードする。その後に正しい環境でビルドすると cmake キャッシュが食い違って失敗するので、`rm -rf target/riscv32imac-esp-espidf/release/build .embuild` で消してからビルドし直す。
3. 単体の `espflash` (3.x) に ELF を直接渡して書き込まないこと。古いブートローダーやイメージ形式で書き込まれ、起動しない (`TG0_WDT_HPSYS` のリセットループ、`Image requires efuse blk rev >= v507.66`)。`cargo espflash` (4.x) を使う。
4. `--monitor` でつながらない場合は、`--no-stub` を付けると書き込める。

> ⚠️ 本番ドングル (`24:EC:4A:CA:91:44`) は同じ USB ID (`303a:1001`) を持つ。ドングルを挿した PC で書き込む場合は、`--port` を必ず明示すること。

## 検証実績

2026-11-14: C6 (`58:e6:c5:15:22:ec`) → stg ドングル → ThinkPad の `sensor_data_reciver` (DRY_RUN) で、次の 3 点を確認した。

- `TX ok` は増え、`fail=0`
- HASH / EOF を受信し、InfluxDB 書き込み内容のログが出た
- スリープ指示 (600 秒) を生成した

## ホストでのテスト

```bash
cargo test --lib --target aarch64-apple-darwin
```
