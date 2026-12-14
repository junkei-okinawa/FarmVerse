# /// script
# requires-python = ">=3.13"
# dependencies = ["bleak"]
# ///
"""近くの EcoFlow 機器 (manufacturer_id 46517) を BLE で探して表示する。接続はしない。"""
import asyncio
import sys

from bleak import BleakScanner

EF_MFR = 46517


async def main(seconds: float) -> None:
    found: dict[str, tuple] = {}

    def cb(dev, adv):
        data = adv.manufacturer_data.get(EF_MFR)
        if data is None:
            return
        # 先頭 1 バイトの後ろにシリアル番号 (ASCII) が入っている
        sn = bytes(data[1:17]).decode("ascii", "replace")
        found[dev.address] = (adv.local_name, sn, adv.rssi)

    async with BleakScanner(cb):
        await asyncio.sleep(seconds)

    if not found:
        print("EcoFlow 機器は見つかりませんでした")
    for addr, (name, sn, rssi) in sorted(found.items(), key=lambda x: -x[1][2]):
        # シリアルは末尾 4 桁だけ表示 (A/B の区別に足りる)
        print(f"{addr}  name={name}  sn={sn[:4]}…{sn[-4:]}  rssi={rssi}dBm")


asyncio.run(main(float(sys.argv[1]) if len(sys.argv) > 1 else 15))
