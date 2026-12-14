# SECP160r1 の ECDH (純 Python)。MicroPython と CPython の両方で動く。
# ヤコビアン座標 (a = -3 の倍算公式) で、点の乗算の途中ではモジュラ逆元を使わない。
import os

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF7FFFFFFF
A = P - 3
B = 0x1C97BEFC54BD7A8B65ACF89F81D4D4ADC565FA45
GX = 0x4A96B5688EF573284664698968C38BB913CBFC82
GY = 0x23A628553168947D59DCC912042351377AC5FB32
N = 0x0100000000000000000001F4C8F927AED3CA752257
FIELD_LEN = 20  # 座標・共有鍵のバイト長 (p は 160 ビット)


def on_curve(x, y):
    return (y * y - (x * x * x + A * x + B)) % P == 0


def _dbl(X, Y, Z):
    if Y == 0 or Z == 0:
        return (0, 1, 0)
    delta = Z * Z % P
    gamma = Y * Y % P
    beta = X * gamma % P
    alpha = 3 * (X - delta) * (X + delta) % P
    X3 = (alpha * alpha - 8 * beta) % P
    Z3 = ((Y + Z) * (Y + Z) - gamma - delta) % P
    Y3 = (alpha * (4 * beta - X3) - 8 * gamma * gamma) % P
    return (X3, Y3, Z3)


def _add_affine(X1, Y1, Z1, x2, y2):
    """ヤコビアン点 (X1,Y1,Z1) + アフィン点 (x2,y2)"""
    if Z1 == 0:
        return (x2, y2, 1)
    Z1Z1 = Z1 * Z1 % P
    U2 = x2 * Z1Z1 % P
    S2 = y2 * Z1 * Z1Z1 % P
    H = (U2 - X1) % P
    r = 2 * (S2 - Y1) % P
    if H == 0:
        return _dbl(X1, Y1, Z1) if r == 0 else (0, 1, 0)
    HH = H * H % P
    I = 4 * HH % P
    J = H * I % P
    V = X1 * I % P
    X3 = (r * r - J - 2 * V) % P
    Y3 = (r * (V - X3) - 2 * Y1 * J) % P
    Z3 = ((Z1 + H) * (Z1 + H) - Z1Z1 - HH) % P
    return (X3, Y3, Z3)


def mul(k, x, y):
    """k * (x, y) をアフィン座標で返す"""
    X, Y, Z = 0, 1, 0
    # MicroPython の int には bit_length() が無いことがあるので、161 ビット分を回す
    # (先頭の 0 のビットでは無限遠点の倍算になり、すぐ返る)
    for i in range(160, -1, -1):
        X, Y, Z = _dbl(X, Y, Z)
        if (k >> i) & 1:
            X, Y, Z = _add_affine(X, Y, Z, x, y)
    if Z == 0:
        raise ValueError("point at infinity")
    zi = pow(Z, P - 2, P)
    zi2 = zi * zi % P
    return (X * zi2 % P, Y * zi2 * zi % P)


def _i2b(v, n):
    return v.to_bytes(n, "big")


def _b2i(b):
    return int.from_bytes(b, "big")


def gen_private():
    while True:
        d = _b2i(os.urandom(21)) % N
        if d > 0:
            return d


def public_bytes(d):
    """公開鍵 X||Y (40 バイト、python-ecdsa の to_string() と同じ形式)"""
    x, y = mul(d, GX, GY)
    return _i2b(x, FIELD_LEN) + _i2b(y, FIELD_LEN)


def shared_secret(d, peer_pub40):
    """共有鍵 (x 座標、20 バイト、python-ecdsa の generate_sharedsecret_bytes() と同じ形式)"""
    qx, qy = _b2i(peer_pub40[:FIELD_LEN]), _b2i(peer_pub40[FIELD_LEN:2 * FIELD_LEN])
    if not on_curve(qx, qy):
        raise ValueError("peer key not on curve")
    x, _ = mul(d, qx, qy)
    return _i2b(x, FIELD_LEN)
