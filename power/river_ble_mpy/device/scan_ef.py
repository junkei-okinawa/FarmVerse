# C6 から EcoFlow 機器 (manufacturer_id 46517) を BLE でスキャンする。接続はしない。
import asyncio

import aioble

EF_MFR = 46517


async def main():
    seen = {}
    async with aioble.scan(15000, interval_us=30000, window_us=30000, active=True) as scanner:
        async for r in scanner:
            for mid, data in r.manufacturer():
                if mid == EF_MFR:
                    sn = bytes(data[1:17]).decode()
                    seen[bytes(r.device.addr)] = (r.name(), sn, r.rssi, r.connectable)
    if not seen:
        print("EcoFlow 機器は見つかりませんでした")
    for addr, (name, sn, rssi, conn) in seen.items():
        print("addr=%s name=%s sn=%s…%s rssi=%d connectable=%s"
              % (":".join("%02x" % b for b in addr), name, sn[:4], sn[-4:], rssi, conn))


asyncio.run(main())
