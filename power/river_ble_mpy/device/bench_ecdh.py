# C6 上で ecdh160 の正しさ (CPython の ecdsa で作ったテストベクター) と速度を確かめる
import gc
import time

import ecdh160

PUB2 = bytes.fromhex("59387ed7cb06a8b888459585789e7b8d4435d744b339b93ca73f1889f6e206ec067c45f1a30e867e")
EXP_PUB1 = "c3e2f2cf7b3c7c05e96ec9c2d12cc2302585b7c44ec305beabd91c48a26261d34dc54a08d010bdfd"
EXP_SHARED = "2128fa27e8eabbd630d2451b340a8e97186e4be8"
D = 0x123456789ABCDEF0123456789ABCDEF012345678

gc.collect()
t = time.ticks_ms()
pub1 = ecdh160.public_bytes(D)
t1 = time.ticks_diff(time.ticks_ms(), t)
t = time.ticks_ms()
sh = ecdh160.shared_secret(D, PUB2)
t2 = time.ticks_diff(time.ticks_ms(), t)
print("公開鍵:", "一致" if pub1.hex() == EXP_PUB1 else "不一致 " + pub1.hex(), "(%d ms)" % t1)
print("共有鍵:", "一致" if sh.hex() == EXP_SHARED else "不一致 " + sh.hex(), "(%d ms)" % t2)

# ランダムな鍵で 5 回 (実際の接続と同じ: 鍵生成 + 共有鍵)
times = []
for _ in range(5):
    gc.collect()
    t = time.ticks_ms()
    d = ecdh160.gen_private()
    ecdh160.shared_secret(d, PUB2)
    ecdh160.public_bytes(d)
    times.append(time.ticks_diff(time.ticks_ms(), t))
print("鍵交換 1 回 (公開鍵 + 共有鍵) ms:", times, "平均 %d ms" % (sum(times) // len(times)))
gc.collect()
print("mem_free:", gc.mem_free())
