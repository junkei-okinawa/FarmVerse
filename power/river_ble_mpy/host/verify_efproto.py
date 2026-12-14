# /// script
# requires-python = ">=3.13"
# dependencies = ["bleak", "bleak-retry-connector", "ecdsa~=0.19", "pycryptodome~=3.23", "protobuf>=6.30"]
# ///
"""efproto.py (移植) と ha-ef-ble の eflib の出力を突き合わせる。"""
import asyncio
import os
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "device"))
sys.path.insert(0, str(HERE.parent / ".ha-ef-ble/custom_components/ef_ble"))

import efproto as ep
from eflib import crc
from eflib.connection import Connection
from eflib.encpacket import EncPacket
from eflib.encryption import Type7Encryption
from eflib.frame_assembler import EncPacketAssembler, SimplePacketAssembler
from eflib.packet import Packet
from eflib.pb import pr705_pb2

rnd = random.Random(1)
ok = 0


def check(name, a, b):
    global ok
    assert a == b, f"{name}: {a!r} != {b!r}"
    ok += 1


async def main():
    for _ in range(200):
        d = os.urandom(rnd.randrange(0, 300))
        check("crc8", ep.crc8(d), crc.crc8(d))
        check("crc16", ep.crc16(d), crc.crc16(d))

    key, iv = os.urandom(16), os.urandom(16)
    enc = Type7Encryption(key, iv)
    for n in (0, 1, 15, 16, 17, 100):
        pt = os.urandom(n)
        check("aes_encrypt", ep.aes_encrypt(key, iv, pt), await enc.encrypt(pt))
        ct = await enc.encrypt(pt)
        check("aes_decrypt", ep.aes_decrypt(key, iv, ct), await enc.decrypt(ct))

    # 平文の command フレーム (ECDH の公開鍵など)
    pl = b"\x01\x00" + os.urandom(40)
    check("simple encode", ep.enc_frame(ep.FRAME_COMMAND, pl), SimplePacketAssembler.encode(pl))

    # 認証パケット (V3) とその暗号化フレーム
    for cmd_id, payload in ((0x89, b""), (0x86, ep.auth_payload("1234567890", "R631XXXXXXXX5033"))):
        p = Packet(0x21, 0x35, 0x35, cmd_id, payload, 0x01, 0x01, 0x03)
        check("packet_bytes", ep.packet_bytes(0x21, 0x35, 0x35, cmd_id, payload), p.to_bytes())
        check("enc frame", ep.enc_frame(ep.FRAME_PROTOCOL, p.to_bytes(), key, iv),
              await EncPacketAssembler(enc).encode(p))

    # 機器から来るデータパケット (V19, XOR, 番兵) を作って、分割して流し込む
    disp = pr705_pb2.DisplayPropertyUpload(
        cms_batt_soc=21.0, bms_batt_soc=21.5, pow_in_sum_w=368.0, pow_out_sum_w=7.0,
        pow_get_ac_in=368.06, plug_in_info_ac_charger_flag=True, pow_get_pv=42.5,
        cms_dsg_rem_time=307, cms_chg_rem_time=43)
    raw = disp.SerializeToString()
    seq = bytes([0x5C, 1, 2, 3])
    # 機器は番兵 (bb bb) も含めて XOR する (eflib は XOR を戻してから番兵を確認する)
    xored = bytes(c ^ seq[0] for c in raw + b"\xbb\xbb")
    inner = Packet(0x02, 0x21, 0xFE, 0x15, xored, 0x01, 0x01, 0x13, seq).to_bytes()
    wire = EncPacket(EncPacket.FRAME_TYPE_PROTOCOL, 0, inner, 0, 0, key, iv).to_bytes()
    wire = b"\x00\x11" + wire + wire  # 前にゴミ、2 フレーム連結

    fr = ep.FrameReader()
    got = []
    for i in range(0, len(wire), 20):  # MTU 23 相当で分割
        got += fr.feed(wire[i:i + 20])
    asm = EncPacketAssembler(enc)
    ref = await asm.reassemble(wire)
    check("frame count", len(got), 2)
    for (ft, body), r in zip(got, ref):
        check("frame decrypt", ep.aes_decrypt(key, iv, body), r)
        mine = ep.parse_packet(ep.aes_decrypt(key, iv, body))
        refp = Packet.from_bytes(r, xor_payload=True)
        check("parse_packet", mine, (refp.src, refp.dst, refp.cmd_set, refp.cmd_id, refp.payload))
        vals = ep.parse_display(mine[4])
        check("protobuf", vals, {"soc": 21.0, "bms_soc": 21.5, "input_w": 368.0, "output_w": 7.0,
                                 "ac_in_w": 368.06, "ac_plugged": True, "pv_w": 42.5,
                                 "dsg_rem_min": 307, "chg_rem_min": 43})

    # セッション鍵
    kd = (HERE.parent / "device" / "keydata.bin").read_bytes()
    for _ in range(300):
        srand = os.urandom(16)
        seed = bytes([rnd.randrange(0, 16), rnd.randrange(1, 256)])
        ref = await Connection._gen_session_key(None, seed, srand)
        check("session_key", ep.session_key(lambda p: kd[p:p + 16], seed, srand), ref)

    print(f"OK: {ok} 件の比較がすべて一致")


asyncio.run(main())
