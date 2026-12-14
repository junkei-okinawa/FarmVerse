# /// script
# requires-python = ">=3.13"
# dependencies = ["ecdsa~=0.19"]
# ///
"""ecdh160.py (自作) と python-ecdsa (ha-ef-ble が使うもの) の結果を突き合わせる。"""
import hashlib
import pathlib
import sys

import ecdsa

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "device"))
import ecdh160

C = ecdsa.SECP160r1
g = C.generator
assert (g.x(), g.y()) == (ecdh160.GX, ecdh160.GY), "G が違う"
assert C.order == ecdh160.N and C.curve.p() == ecdh160.P and C.curve.b() == ecdh160.B
assert C.curve.a() % C.curve.p() == ecdh160.A, "a が違う"
print("曲線パラメーター: 一致")

for i in range(20):
    # 自作側の秘密鍵 d1 と、ecdsa 側 (機器役) の秘密鍵
    d1 = ecdh160.gen_private()
    sk1 = ecdsa.SigningKey.from_secret_exponent(d1, curve=C)
    sk2 = ecdsa.SigningKey.generate(curve=C)
    pub1 = ecdh160.public_bytes(d1)
    assert pub1 == sk1.get_verifying_key().to_string(), "公開鍵が違う"
    pub2 = sk2.get_verifying_key().to_string()
    assert len(pub2) == 40
    mine = ecdh160.shared_secret(d1, pub2)
    ref = ecdsa.ECDH(C, sk1, sk2.get_verifying_key()).generate_sharedsecret_bytes()
    ref2 = ecdsa.ECDH(C, sk2, ecdsa.VerifyingKey.from_string(pub1, curve=C)).generate_sharedsecret_bytes()
    assert mine == ref == ref2, f"共有鍵が違う {mine.hex()} {ref.hex()}"
print(f"公開鍵の形式: {len(pub1)} バイト、共有鍵: {len(ref)} バイト")
print("20 組の鍵で、公開鍵・共有鍵ともに python-ecdsa と一致")
# 参考: ha-ef-ble と同じ派生 (AES 鍵 = 共有鍵の先頭 16 バイト、IV = MD5(共有鍵))
print("例: key", ref[:16].hex(), "iv", hashlib.md5(ref).hexdigest())

# C6 で同じ値になるかを確かめるための固定テストベクター
d = 0x123456789ABCDEF0123456789ABCDEF012345678
sk2 = ecdsa.SigningKey.from_secret_exponent(0xFEDCBA9876543210FEDCBA9876543210FEDCBA98, curve=C)
print("VECTOR pub2", sk2.get_verifying_key().to_string().hex())
print("VECTOR expect_pub1", ecdsa.SigningKey.from_secret_exponent(d, curve=C).get_verifying_key().to_string().hex())
print("VECTOR expect_shared", ecdsa.ECDH(C, ecdsa.SigningKey.from_secret_exponent(d, curve=C), sk2.get_verifying_key()).generate_sharedsecret_bytes().hex())
