# TP-Link Tapo (P110M など) のローカル API (KLAP v2) クライアント。
# プロトコルの手順は python-kasa 0.13.0 (GPL-3.0-or-later) の
# kasa/transports/klaptransport.py (KlapTransportV2、KlapEncryptionSession) を読んで確認し、
# MicroPython 向けに新しく書いた (python-kasa のコードの複製は含まない。../THIRD_PARTY.md)。
# MicroPython と CPython の両方で動く (CPython では pycryptodome を使う)。
#
# 認証に使うのは auth_hash = SHA256(SHA1(メール) + SHA1(パスワード)) だけで、
# パスワードそのものは持たない。
import hashlib
import json
import os
import socket
import struct

try:
    import cryptolib  # MicroPython

    def _aes_cbc(key, iv, data, encrypt):
        c = cryptolib.aes(key, 2, iv)
        return c.encrypt(data) if encrypt else c.decrypt(data)

except ImportError:  # CPython (検証用)
    from Crypto.Cipher import AES

    def _aes_cbc(key, iv, data, encrypt):
        c = AES.new(key, AES.MODE_CBC, iv)
        return c.encrypt(data) if encrypt else c.decrypt(data)

try:
    from binascii import b2a_base64

    def _b64(b):
        return b2a_base64(b).strip().decode()
except ImportError:  # pragma: no cover
    import base64

    def _b64(b):
        return base64.b64encode(b).decode()


def _sha256(b):
    return hashlib.sha256(b).digest()


def _sha1(b):
    return hashlib.sha1(b).digest()


def auth_hash(email, password):
    """C6 に置く値を PC 側で作るための関数 (C6 ではパスワードを扱わない)"""
    return _sha256(_sha1(email.encode()) + _sha1(password.encode()))


def handshake1_hash(local_seed, remote_seed, ah):
    return _sha256(local_seed + remote_seed + ah)


def handshake2_hash(local_seed, remote_seed, ah):
    return _sha256(remote_seed + local_seed + ah)


def _i32(v):
    """符号付き 32 ビットの範囲に丸める (seq の桁あふれ対策)"""
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


class KlapSession:
    """暗号化セッション (python-kasa の KlapEncryptionSession と同じ計算)"""

    def __init__(self, local_seed, remote_seed, ah):
        base = local_seed + remote_seed + ah
        self.key = _sha256(b"lsk" + base)[:16]
        full_iv = _sha256(b"iv" + base)
        self.iv12 = full_iv[:12]
        self.seq = struct.unpack(">i", full_iv[-4:])[0]
        self.sig = _sha256(b"ldk" + base)[:28]

    def _iv(self, seq):
        return self.iv12 + struct.pack(">i", seq)

    def encrypt(self, msg):
        """(署名 + 暗号文, seq) を返す"""
        self.seq = _i32(self.seq + 1)
        n = 16 - len(msg) % 16
        ct = _aes_cbc(self.key, self._iv(self.seq), msg + bytes([n]) * n, True)
        sig = _sha256(self.sig + struct.pack(">i", self.seq) + ct)
        return sig + ct, self.seq

    def is_signed(self, msg, seq):
        return msg[:32] == _sha256(self.sig + struct.pack(">i", seq) + msg[32:])

    def decrypt(self, msg, seq):
        d = _aes_cbc(self.key, self._iv(seq), msg[32:], False)
        n = d[-1]
        if not 1 <= n <= 16 or d[-n:] != bytes([n]) * n:
            raise ValueError("bad padding")
        return d[:-n]


class KlapError(Exception):
    pass


class _Http:
    """最小限の HTTP/1.1 クライアント (1 本の TCP 接続を使い回す)"""

    def __init__(self, host, port=80, timeout=10):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock = None
        self.buf = b""

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.buf = b""

    def _connect(self):
        addr = socket.getaddrinfo(self.host, self.port)[0][-1]
        s = socket.socket()
        s.settimeout(self.timeout)
        s.connect(addr)
        self.sock = s
        self.buf = b""

    def _recv_until(self, n=None, marker=None):
        while True:
            if marker is not None:
                i = self.buf.find(marker)
                if i >= 0:
                    out = self.buf[:i]
                    self.buf = self.buf[i + len(marker):]
                    return out
            elif len(self.buf) >= n:
                out = self.buf[:n]
                self.buf = self.buf[n:]
                return out
            chunk = self.sock.recv(1024)
            if not chunk:
                raise OSError("connection closed")
            self.buf += chunk

    def post(self, path, body, cookie=None):
        """(status, headers(dict, 小文字), body) を返す"""
        for attempt in (0, 1):
            if self.sock is None:
                self._connect()
            req = "POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/octet-stream\r\n" \
                  "Content-Length: %d\r\nConnection: keep-alive\r\n" % (path, self.host, len(body))
            if cookie:
                req += "Cookie: %s\r\n" % cookie
            try:
                self.sock.send(req.encode() + b"\r\n" + body)
                head = self._recv_until(marker=b"\r\n\r\n").decode()
                break
            except OSError:
                # 機器が keep-alive の接続を閉じていたら、1 回だけつなぎ直す
                self.close()
                if attempt:
                    raise
        lines = head.split("\r\n")
        status = int(lines[0].split(" ")[1])
        headers = {}
        for ln in lines[1:]:
            k, _, v = ln.partition(":")
            k = k.strip().lower()
            v = v.strip()
            headers[k] = headers[k] + "; " + v if k in headers else v
        n = int(headers.get("content-length", "0"))
        data = self._recv_until(n=n) if n else b""
        if headers.get("connection", "").lower() == "close":
            self.close()
        return status, headers, data


class TapoKlap:
    """使い方: t = TapoKlap("192.168.0.25", auth_hash_bytes); t.request("get_device_info")"""

    def __init__(self, host, ah, timeout=10):
        self.http = _Http(host, timeout=timeout)
        self.ah = ah
        self.session = None
        self.cookie = None
        self.terminal_uuid = _b64(os.urandom(16))

    def close(self):
        self.http.close()
        self.session = None

    def handshake(self):
        self.session = None
        self.http.close()
        local_seed = os.urandom(16)
        st, hd, data = self.http.post("/app/handshake1", local_seed)
        if st != 200 or len(data) != 48:
            raise KlapError("handshake1: status %d len %d" % (st, len(data)))
        remote_seed, server_hash = data[:16], data[16:]
        if handshake1_hash(local_seed, remote_seed, self.ah) != server_hash:
            raise KlapError("handshake1: 認証ハッシュが一致しない (メール・パスワードを確認)")
        cookie = None
        for part in hd.get("set-cookie", "").replace(",", ";").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "TP_SESSIONID":
                cookie = "TP_SESSIONID=" + v
        if cookie is None:
            raise KlapError("handshake1: TP_SESSIONID が無い")
        self.cookie = cookie
        st, _, _ = self.http.post("/app/handshake2",
                                  handshake2_hash(local_seed, remote_seed, self.ah), cookie)
        if st != 200:
            raise KlapError("handshake2: status %d" % st)
        self.session = KlapSession(local_seed, remote_seed, self.ah)

    def request(self, method, params=None, _retry=True):
        if self.session is None:
            self.handshake()
        req = {"method": method, "terminal_uuid": self.terminal_uuid}
        if params is not None:
            req["params"] = params
        payload, seq = self.session.encrypt(json.dumps(req).encode())
        st, _, data = self.http.post("/app/request?seq=%d" % seq, payload, self.cookie)
        if st == 403 and _retry:
            # セッション切れ: ハンドシェイクからやり直す
            self.session = None
            return self.request(method, params, False)
        if st != 200:
            raise KlapError("request %s: status %d" % (method, st))
        if len(data) < 48 or (len(data) - 32) % 16 or not self.session.is_signed(data, seq):
            raise KlapError("request %s: 署名・長さが不正 (%d バイト)" % (method, len(data)))
        resp = json.loads(self.session.decrypt(data, seq))
        if resp.get("error_code", 0) != 0:
            raise KlapError("request %s: error_code %s" % (method, resp.get("error_code")))
        return resp.get("result", {})
