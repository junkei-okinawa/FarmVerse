# EcoFlow BLE プロトコル (River 3 Plus, encrypt_type 7) の通信路に依存しない部分。
# rabits/ha-ef-ble の eflib (packet.py, encpacket.py, frame_assembler.py, crc.py,
# encryption.py, connection.py の認証部分) を MicroPython 向けに移植したもの。
# MicroPython と CPython の両方で動く (CPython では pycryptodome を使う)。
#
# 元のコード: https://github.com/rabits/ha-ef-ble (commit f5455a4)
#   Apache License 2.0。移植した範囲と変更点は ../THIRD_PARTY.md を参照。
import hashlib
import struct

try:
    import cryptolib  # MicroPython

    def _aes_cbc(key, iv, data, encrypt):
        # cryptolib のオブジェクトは連鎖の状態を持つので、メッセージごとに作り直す
        c = cryptolib.aes(key, 2, iv)
        return c.encrypt(data) if encrypt else c.decrypt(data)

except ImportError:  # CPython (検証用)
    from Crypto.Cipher import AES

    def _aes_cbc(key, iv, data, encrypt):
        c = AES.new(key, AES.MODE_CBC, iv)
        return c.encrypt(data) if encrypt else c.decrypt(data)


# ---- CRC (crc8: poly 0x07 / crc16: CRC-16/ARC) -------------------------------------
def _crc8_table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        t.append(c)
    return t


def _crc16_table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
        t.append(c)
    return t


_T8 = _crc8_table()
_T16 = _crc16_table()


def crc8(data):
    c = 0
    for b in data:
        c = _T8[c ^ b]
    return c


def crc16(data):
    c = 0
    for b in data:
        c = _T16[(c ^ b) & 0xFF] ^ (c >> 8)
    return c


# ---- AES-128-CBC (PKCS#7) ----------------------------------------------------------
def aes_encrypt(key, iv, plaintext):
    n = 16 - len(plaintext) % 16
    return _aes_cbc(key, iv, plaintext + bytes([n]) * n, True)


def aes_decrypt(key, iv, ciphertext):
    # 機器と同じく、16 バイト単位に満たない末尾は捨てる。パディングが不正なら、そのまま返す
    aligned = len(ciphertext) - len(ciphertext) % 16
    if aligned == 0:
        return ciphertext
    d = _aes_cbc(key, iv, ciphertext[:aligned], False)
    n = d[-1]
    if 1 <= n <= 16 and d[-n:] == bytes([n]) * n:
        return d[:-n]
    return d


# ---- EncPacket (0x5A5A のフレーム) ------------------------------------------------
FRAME_COMMAND = 0x00
FRAME_PROTOCOL = 0x01


def enc_frame(frame_type, payload, key=None, iv=None):
    if key is not None:
        payload = aes_encrypt(key, iv, payload)
    data = b"\x5a\x5a" + bytes([frame_type << 4]) + b"\x01" + struct.pack("<H", len(payload) + 2)
    data += payload
    return data + struct.pack("<H", crc16(data))


class FrameReader:
    """通知のバイト列から EncPacket のフレームを取り出す (分割・連結に対応)"""

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        """完全なフレームを [(frame_type, payload), ...] で返す"""
        data = self.buf + bytes(data)
        self.buf = b""
        out = []
        while data:
            s = data.find(b"\x5a\x5a")
            if s < 0:
                data = b""
                break
            data = data[s:]
            if len(data) < 8:
                break
            plen = struct.unpack("<H", data[4:6])[0]
            if plen > 10000:
                data = data[2:]
                continue
            end = 6 + plen
            if end > len(data):
                nxt = data[2:].find(b"\x5a\x5a")
                if nxt >= 0:
                    data = data[2 + nxt:]
                    continue
                break
            body = data[6:end - 2]
            if crc16(data[0:6] + body) != struct.unpack("<H", data[end - 2:end])[0]:
                data = data[2:]
                continue
            out.append((data[2] >> 4, body))
            data = data[end:]
        self.buf = data
        return out


# ---- Packet (内側の 0xAA パケット, V3 / V19) ---------------------------------------
def packet_bytes(src, dst, cmd_set, cmd_id, payload=b"", dsrc=1, ddst=1, version=3,
                 seq=b"\x00\x00\x00\x00"):
    d = b"\xaa" + bytes([version]) + struct.pack("<H", len(payload))
    d += bytes([crc8(d)])
    d += b"\x0d" + seq + b"\x00\x00" + bytes([src, dst])
    if version >= 3:
        d += bytes([dsrc, ddst])
    d += bytes([cmd_set, cmd_id]) + payload
    return d + struct.pack("<H", crc16(d))


def parse_packet(data, xor_payload=True):
    """(src, dst, cmd_set, cmd_id, payload) を返す。不正なら None"""
    if len(data) < 20 or data[0] != 0xAA:
        return None
    vb = data[1]
    version = vb & 0x0F
    sentinel = (vb & 0x10) != 0
    if version != 3:
        return None  # River 3 Plus は V3 / V19 だけ
    plen = struct.unpack("<H", data[2:4])[0]
    if (not sentinel and data[-2:] != b"\xbb\xbb"
            and crc16(data[:-2]) != struct.unpack("<H", data[-2:])[0]):
        return None
    if crc8(data[:4]) != data[4]:
        return None
    seq = data[6:10]
    src, dst, _dsrc, _ddst, cmd_set, cmd_id = data[12:18]
    payload = b""
    if plen > 0:
        payload = data[18:18 + plen]
        if xor_payload and seq[0] != 0:
            k = seq[0]
            payload = bytes(c ^ k for c in payload)
        if sentinel and payload[-2:] == b"\xbb\xbb":
            payload = payload[:-2]
    return (src, dst, cmd_set, cmd_id, payload)


# ---- 認証 --------------------------------------------------------------------------
def session_key(keydata_read16, seed, srand):
    """keydata_read16(pos) は鍵テーブルの pos から 16 バイトを返す関数"""
    pos = seed[0] * 0x10 + ((seed[1] - 1) & 0xFF) * 0x100
    k = keydata_read16(pos)
    if len(k) != 16:
        raise ValueError("keydata out of range: pos=%d" % pos)
    # 元の実装は 8 バイトずつ <Q で読み書きし直しているが、結果は元のバイト列と同じ
    return hashlib.md5(k + bytes(srand[:16])).digest()


def auth_payload(user_id, dev_sn, lowercase=False):
    h = hashlib.md5((user_id + dev_sn).encode()).digest()
    fmt = "%02x" if lowercase else "%02X"
    return "".join(fmt % c for c in h).encode()


AUTH_ERRORS = {0: None, 1: "NeedRefreshToken", 2: "DeviceInternalError",
               3: "DeviceAlreadyBound", 4: "NeedBindInstallFirst",
               5: "AppSendDataError", 6: "WrongKey", 7: "MaximumDevicesError"}


def encrypt_type_from_adv(mfr_data):
    """広告の manufacturer data (EcoFlow, 46517) から encrypt_type を取り出す"""
    flags = mfr_data[22] if len(mfr_data) > 19 else 0b0111000
    return (flags & 0b0111000) >> 3


# ---- protobuf (pr705.DisplayPropertyUpload) の必要な項目だけを読む ----------------
FIELDS = {
    3: ("input_w", "f"),            # pow_in_sum_w
    4: ("output_w", "f"),           # pow_out_sum_w
    54: ("ac_in_w", "f"),           # pow_get_ac_in
    202: ("ac_plugged", "b"),       # plug_in_info_ac_charger_flag
    242: ("bms_soc", "f"),          # bms_batt_soc
    262: ("soc", "f"),              # cms_batt_soc
    268: ("dsg_rem_min", "u"),      # cms_dsg_rem_time
    269: ("chg_rem_min", "u"),      # cms_chg_rem_time
    361: ("pv_w", "f"),             # pow_get_pv (太陽光入力)
}


def _varint(b, i):
    r = 0
    s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if not c & 0x80:
            return r, i
        s += 7


def parse_display(buf, out=None):
    """読めたところまでの値を返す (途中で切れたデータでも、それまでの値は使う)"""
    out = {} if out is None else out
    try:
        _parse_display(buf, out)
    except (IndexError, ValueError):
        out["_truncated"] = True
    return out


def _parse_display(buf, out):
    i = 0
    n = len(buf)
    while i < n:
        key, i = _varint(buf, i)
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(buf, i)
        elif wt == 1:
            v = buf[i:i + 8]
            i += 8
        elif wt == 2:
            ln, i = _varint(buf, i)
            v = buf[i:i + ln]
            i += ln
        elif wt == 5:
            v = buf[i:i + 4]
            i += 4
        else:
            raise ValueError("wire type %d" % wt)
        f = FIELDS.get(fno)
        if f is None:
            continue
        name, kind = f
        if kind == "f" and wt == 5:
            out[name] = round(struct.unpack("<f", v)[0], 2)
        elif kind == "b" and wt == 0:
            out[name] = bool(v)
        elif kind == "u" and wt == 0:
            out[name] = v
