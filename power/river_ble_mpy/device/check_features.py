# MicroPython (ESP32-C6) で BLE 見張りに必要な機能があるかを確認する
import gc
import sys

print("version:", sys.version, sys.implementation)
gc.collect()
print("mem_free:", gc.mem_free(), "mem_alloc:", gc.mem_alloc())


def check(name, fn):
    try:
        r = fn()
        print("OK  ", name, "" if r is None else r)
    except Exception as e:
        print("NG  ", name, repr(e))


import hashlib

check("hashlib.sha256", lambda: hashlib.sha256(b"abc").digest().hex()[:16])
check("hashlib.sha1", lambda: hashlib.sha1(b"abc").digest().hex()[:16])
check("hashlib.md5", lambda: hashlib.md5(b"abc").digest().hex())  # 期待値 900150983cd24fb0d6963f7d28e17f72


def aes_cbc():
    import cryptolib
    key = bytes(range(16)); iv = bytes(16)
    c = cryptolib.aes(key, 2, iv).encrypt(b"0123456789abcdef")
    p = cryptolib.aes(key, 2, iv).decrypt(c)
    assert p == b"0123456789abcdef"
    return c.hex()[:16]


check("cryptolib AES-128-CBC", aes_cbc)
check("os.urandom", lambda: __import__("os").urandom(4).hex())


def bigint():
    p = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF7FFFFFFF  # secp160r1 の p
    x = pow(3, p - 2, p)  # 3 引数の pow (モジュラ逆元に使う)
    assert (3 * x) % p == 1
    return "pow3 ok"


check("bigint + pow(a,b,m)", bigint)


def ble():
    import bluetooth
    b = bluetooth.BLE()
    b.active(True)
    mac = b.config("mac")
    b.active(False)
    return mac


check("bluetooth.BLE", ble)
check("aioble import", lambda: __import__("aioble") and "installed")
check("asyncio", lambda: __import__("asyncio") and "ok")
check("network.WLAN", lambda: __import__("network").WLAN and "ok")
check("machine.WDT", lambda: __import__("machine").WDT and "ok")
import os

print("fs:", os.statvfs("/"))
