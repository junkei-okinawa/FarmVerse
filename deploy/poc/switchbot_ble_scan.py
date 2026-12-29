# /// script
# requires-python = ">=3.12"
# dependencies = ["bleak==0.22.3", "pyswitchbot==0.62.2"]
# ///
"""SwitchBot BLE 受信 PoC: ホスト (ThinkPad) の設置場所から SwitchBot 機器を受信できるかを確認する。

本番 (switchbot-ble-to-influxdb) と同じライブラリ・同じスキャン時間 (60 秒) で複数回スキャンし、
機器ごとの検出率と RSSI を出す。InfluxDB には書き込まない。

    uv run deploy/poc/switchbot_ble_scan.py --rounds 5 --target CA:5F:45:86:47:93
"""

import argparse
import asyncio
import statistics
import time

from bleak import BleakScanner
from switchbot.adv_parser import parse_advertisement_data


async def scan_once(seconds: float) -> dict[str, dict]:
    found: dict[str, dict] = {}

    def callback(device, adv) -> None:
        parsed = parse_advertisement_data(device, adv)
        if not parsed:
            return
        entry = found.setdefault(parsed.address, {"rssi": [], "model": parsed.data.get("modelFriendlyName"), "data": {}})
        entry["rssi"].append(adv.rssi)
        entry["data"] = parsed.data.get("data", {})

    async with BleakScanner(detection_callback=callback):
        await asyncio.sleep(seconds)
    return found


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--target", action="append", default=[], help="検出率を確認したい MAC (複数指定可)")
    args = ap.parse_args()

    hits: dict[str, int] = {}
    rssi_all: dict[str, list[int]] = {}
    models: dict[str, str] = {}
    for i in range(1, args.rounds + 1):
        found = await scan_once(args.seconds)
        stamp = time.strftime("%H:%M:%S")
        summary = ", ".join(
            f"{mac} rssi={max(e['rssi'])} temp={e['data'].get('temperature')} hum={e['data'].get('humidity')}"
            for mac, e in sorted(found.items())
        ) or "(なし)"
        print(f"[{stamp}] round {i}/{args.rounds}: {summary}", flush=True)
        for mac, e in found.items():
            hits[mac] = hits.get(mac, 0) + 1
            rssi_all.setdefault(mac, []).extend(e["rssi"])
            models[mac] = e["model"]

    print("\n== 結果 (検出回数 / ラウンド数, RSSI 中央値・最小)")
    for mac in sorted(set(hits) | {t.upper() for t in args.target}):
        n = hits.get(mac, 0)
        r = rssi_all.get(mac, [])
        rssi = f"median={statistics.median(r):.0f} min={min(r)}" if r else "-"
        mark = " ← target" if mac in {t.upper() for t in args.target} else ""
        print(f"{mac} {models.get(mac, '?')}: {n}/{args.rounds}  {rssi}{mark}")


if __name__ == "__main__":
    asyncio.run(main())
