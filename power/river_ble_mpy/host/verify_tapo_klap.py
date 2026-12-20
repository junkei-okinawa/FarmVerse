# /// script
# requires-python = ">=3.13"
# dependencies = ["python-kasa==0.13.0", "pycryptodome~=3.23"]
# ///
"""device/tapo_klap.py と python-kasa (KLAP v2) の計算結果を突き合わせる。通信はしない。"""
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "device"))

import tapo_klap as tk
from kasa.credentials import Credentials
from kasa.transports.klaptransport import KlapEncryptionSession, KlapTransportV2

ok = 0


def check(name, a, b):
    global ok
    assert a == b, f"{name}: {a!r} != {b!r}"
    ok += 1


for email, pw in (("user@example.com", "pass"), ("Ünïcode@例え.jp", "パスワード123"), ("", "")):
    check("auth_hash", tk.auth_hash(email, pw),
          KlapTransportV2.generate_auth_hash(Credentials(email, pw)))

for _ in range(50):
    ls, rs, ah = os.urandom(16), os.urandom(16), os.urandom(32)
    check("handshake1", tk.handshake1_hash(ls, rs, ah),
          KlapTransportV2.handshake1_seed_auth_hash(ls, rs, ah))
    check("handshake2", tk.handshake2_hash(ls, rs, ah),
          KlapTransportV2.handshake2_seed_auth_hash(ls, rs, ah))

    mine, ref = tk.KlapSession(ls, rs, ah), KlapEncryptionSession(ls, rs, ah)
    for n in range(3):  # seq を進めながら比べる
        msg = json.dumps({"method": "get_device_info", "n": n, "pad": "x" * (n * 7)}).encode()
        a, sa = mine.encrypt(msg)
        b, sb = ref.encrypt(msg)
        check("encrypt", (a, sa), (b, sb))
        check("is_signed", mine.is_signed(b, sb), ref.is_signed(b, sb))
        check("decrypt", mine.decrypt(b, sb).decode(), ref.decrypt(b))

# seq の桁あふれ (python-kasa は struct.error になる。こちらは符号付き 32 ビットで回る)
s = tk.KlapSession(b"\0" * 16, b"\0" * 16, b"\0" * 32)
s.seq = 0x7FFFFFFF
check("seq wrap", s.encrypt(b"{}")[1], -0x80000000)

print(f"OK: {ok} 件の比較がすべて一致")
