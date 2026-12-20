# C6 (MicroPython) から River 3 Plus に BLE で接続し、認証して値を読むだけの試験。
# 設定の書き込みはしない (時刻の問い合わせにも応答しない)。
# 必要なファイル: /ecdh160.py /efproto.py /keydata.bin /ecoflow_user_id
import asyncio
import gc
import hashlib
import time
from collections import deque

import aioble
import bluetooth
import ecdh160
import efproto as ep

SN_SUFFIX = "6827"   # River B (River A は 5033)
READ_SECONDS = 60
EF_MFR = 46517
UUIDS = (  # (write, notify)
    (bluetooth.UUID("6e400002-b5a3-f393-e0a9-e50e24dcca9e"),
     bluetooth.UUID("6e400003-b5a3-f393-e0a9-e50e24dcca9e")),
    (bluetooth.UUID("00000002-0000-1000-8000-00805f9b34fb"),
     bluetooth.UUID("00000003-0000-1000-8000-00805f9b34fb")),
    # River 3 Plus は 16 ビットの短い形で公開している (MicroPython では 128 ビット形と一致しない)
    (bluetooth.UUID(0x0002), bluetooth.UUID(0x0003)),
)

_kd = open("/keydata.bin", "rb")


def kd16(pos):
    _kd.seek(pos)
    return _kd.read(16)


def log(*a):
    print("%7d" % time.ticks_ms(), *a)


async def find_device():
    async with aioble.scan(20000, interval_us=30000, window_us=30000, active=True) as sc:
        async for r in sc:
            for mid, data in r.manufacturer():
                if mid == EF_MFR:
                    sn = bytes(data[1:17]).decode()
                    if sn.endswith(SN_SUFFIX):
                        return r.device, sn, bytes(data)
    return None, None, None


async def find_chars(conn):
    # aioble は探索を同時に 1 つしかできないので、サービスを全部集めてから特性を探す
    svcs = []
    async for svc in conn.services():
        svcs.append(svc)
    chars = {}
    for svc in svcs:
        async for ch in svc.characteristics():
            chars[ch.uuid] = ch
    for w, n in UUIDS:
        if w in chars and n in chars:
            return chars[w], chars[n]
    raise RuntimeError("EcoFlow の GATT が見つからない: %s" % list(chars))


class Link:
    def __init__(self, wch, nch):
        self.w = wch
        self.n = nch
        self.reader = ep.FrameReader()
        self.pending = []

    async def send(self, data):
        await self.w.write(data, response=True, timeout_ms=3000)

    async def frames(self, timeout_ms):
        """フレームを 1 つずつ返す"""
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while True:
            if self.pending:
                return self.pending.pop(0)
            left = time.ticks_diff(deadline, time.ticks_ms())
            if left <= 0:
                raise asyncio.TimeoutError()
            data = await self.n.notified(timeout_ms=left)
            self.pending += self.reader.feed(data)

    async def simple_reply(self, expected_type, min_len, timeout_ms=10000):
        while True:
            ft, body = await self.frames(timeout_ms)
            if ft == ep.FRAME_COMMAND and body[:1] == bytes([expected_type]) and len(body) >= min_len:
                return body
            log("simple: 読み飛ばし", ft, body[:8].hex())


async def main():
    user_id = open("/ecoflow_user_id").read().strip()
    log("スキャン中…")
    dev, sn, mfr = await find_device()
    if dev is None:
        log("見つからない")
        return
    et = ep.encrypt_type_from_adv(mfr)
    log("発見", dev, "sn=…" + sn[-4:], "encrypt_type=%d" % et)
    if et != 7:
        log("encrypt_type 7 以外は未対応")
        return

    bluetooth.BLE().config(mtu=247)
    t0 = time.ticks_ms()
    conn = await dev.connect(timeout_ms=15000)
    try:
        try:
            mtu = await conn.exchange_mtu(247)
        except Exception as e:
            # OSError 120 (EALREADY): 接続時に NimBLE が自動で交換済みのことがある
            await asyncio.sleep_ms(300)
            mtu = "%s (exchange_mtu: %r)" % (getattr(conn, "mtu", "?"), e)
        log("接続 (%d ms), MTU=%s" % (time.ticks_diff(time.ticks_ms(), t0), mtu))
        wch, nch = await find_chars(conn)
        if not getattr(conn, "mtu", None):
            try:
                await conn.exchange_mtu(247)
            except Exception as e:
                log("MTU 交換 (再試行) 失敗: %r" % e)
        log("GATT OK, MTU=%s" % getattr(conn, "mtu", None))
        await nch.subscribe(notify=True)
        nch._notify_queue = deque((), 64)  # aioble の既定 (1 件) では通知を取りこぼす
        link = Link(wch, nch)

        # A. ECDH (SECP160r1)
        d = ecdh160.gen_private()
        pub = ecdh160.public_bytes(d)
        await link.send(ep.enc_frame(ep.FRAME_COMMAND, b"\x01\x00" + pub))
        r = await link.simple_reply(0x01, 43)
        size = {1: 52, 2: 56, 3: 64, 4: 64}.get(r[2], 40)
        log("A: 機器の公開鍵 type=%d size=%d" % (r[2], size))
        shared = ecdh160.shared_secret(d, r[3:3 + size])
        key, iv = shared[:16], hashlib.md5(shared).digest()

        # B. セッション鍵
        await link.send(ep.enc_frame(ep.FRAME_COMMAND, b"\x02"))
        r = await link.simple_reply(0x02, 33)
        info = ep.aes_decrypt(key, iv, r[1:])
        key = ep.session_key(kd16, info[16:18], info[:16])
        log("B: セッション鍵 OK")

        async def packets(timeout_ms):
            while True:
                ft, body = await link.frames(timeout_ms)
                if ft == ep.FRAME_COMMAND:
                    continue  # 平文の再送 (ハンドシェイクの複製) は捨てる
                p = ep.parse_packet(ep.aes_decrypt(key, iv, body))
                if p is None:
                    log("復号・解析できないフレーム", len(body))
                    continue
                return p

        def send_pkt(cmd_id, payload=b""):
            raw = ep.packet_bytes(0x21, 0x35, 0x35, cmd_id, payload)
            return link.send(ep.enc_frame(ep.FRAME_PROTOCOL, raw, key, iv))

        # C. 認証状態
        await send_pkt(0x89)
        while True:
            p = await packets(10000)
            if p[0] == 0x35 and p[2] == 0x35:
                log("C: 認証状態 payload=%s" % p[4].hex())
                break
            log("C: 他のパケット", p[:4])

        # D. ログイン (MD5(UserID + SN))
        await send_pkt(0x86, ep.auth_payload(user_id, sn))
        values = {}
        authed = False
        deadline = time.ticks_add(time.ticks_ms(), READ_SECONDS * 1000)
        last_print = 0
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            try:
                p = await packets(5000)
            except asyncio.TimeoutError:
                log("5 秒間データなし")
                continue
            src, _dst, cs, ci, pl = p
            if src == 0x35 and cs == 0x35 and ci == 0x86:
                err = ep.AUTH_ERRORS.get(pl[0] if len(pl) == 1 else -1, "Unknown")
                log("D: 認証の応答 payload=%s -> %s" % (pl.hex(), err or "成功"))
                if err:
                    return
                authed = True
                log("認証まで %d ms" % time.ticks_diff(time.ticks_ms(), t0))
            elif src == 0x02 and cs == 0xFE and ci == 0x15:
                ep.parse_display(pl, values)
                if not authed:
                    authed = True
                    log("認証完了 (最初のデータ受信) %d ms" % time.ticks_diff(time.ticks_ms(), t0))
                if time.ticks_diff(time.ticks_ms(), last_print) > 5000:
                    last_print = time.ticks_ms()
                    gc.collect()
                    log(" ".join("%s=%s" % kv for kv in sorted(values.items())), "free=%d" % gc.mem_free())
            elif src == 0x35 and cs == 0x01:
                log("時刻の問い合わせ (cmd_id=0x%02x) は応答しない" % ci)
            else:
                log("その他のパケット src=%02x cs=%02x ci=%02x len=%d" % (src, cs, ci, len(pl)))
    finally:
        await conn.disconnect()
        log("切断")


asyncio.run(main())
