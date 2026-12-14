# /// script
# requires-python = ">=3.13"
# dependencies = ["bleak", "bleak-retry-connector", "ecdsa~=0.19", "pycryptodome~=3.23", "protobuf>=6.30"]
# ///
"""River 3 Plus に BLE で接続し、読み取りだけを行う (設定の書き込みはしない)。

使い方: uv run --script ef_read.py <シリアル末尾4桁> [秒数]
User ID は同じディレクトリの ecoflow_user_id から読む。
"""
import asyncio
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / ".ha-ef-ble/custom_components/ef_ble"))

import eflib
from bleak import BleakScanner

EF_MFR = 46517
PROPS = [
    "battery_level", "battery_level_main",
    "dc_input_power", "ac_input_power", "input_power", "output_power",
    "plugged_in_ac", "remaining_time_charging", "remaining_time_discharging",
]


async def find(suffix: str, timeout: float = 20.0):
    hit: dict = {}

    def cb(dev, adv):
        d = adv.manufacturer_data.get(EF_MFR)
        if d and bytes(d[1:17]).decode("ascii", "replace").endswith(suffix):
            hit["v"] = (dev, adv)

    async with BleakScanner(cb):
        t0 = time.monotonic()
        while "v" not in hit and time.monotonic() - t0 < timeout:
            await asyncio.sleep(0.5)
    return hit.get("v")


async def main(suffix: str, seconds: float) -> int:
    user_id = (HERE.parent / "ecoflow_user_id").read_text().strip()
    found = await find(suffix)
    if not found:
        print(f"シリアル末尾 {suffix} の機器が見つかりません")
        return 1
    dev = eflib.NewDevice(*found)
    print(f"機器: {type(dev).__module__}.{type(dev).__name__} ({dev.device})")

    t0 = time.monotonic()
    await dev.connect(user_id=user_id, max_attempts=3)
    try:
        await dev.wait_connected(timeout=60)
    except Exception as e:  # noqa: BLE001
        print(f"接続・認証に失敗: {e!r} (状態: {dev.connection_state})")
        await dev.disconnect()
        return 1
    print(f"認証まで {time.monotonic() - t0:.1f} 秒 (状態: {dev.connection_state})")

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        await asyncio.sleep(5)
        vals = {p: getattr(dev, p, None) for p in PROPS}
        print(time.strftime("%H:%M:%S"), "  ".join(f"{k}={v}" for k, v in vals.items()))
    await dev.disconnect()
    print("切断しました")
    return 0


sys.exit(asyncio.run(main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 60)))
