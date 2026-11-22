"""deploy/host/farmverse-river3 のプロトコル処理のテスト。

実行: uv run --no-project --with pytest pytest deploy/host/tests
"""

import importlib.machinery
import importlib.util
import struct
from pathlib import Path

import pytest

_path = Path(__file__).resolve().parent.parent / "farmverse-river3"
_loader = importlib.machinery.SourceFileLoader("farmverse_river3", str(_path))
_spec = importlib.util.spec_from_loader("farmverse_river3", _loader)
river3 = importlib.util.module_from_spec(_spec)
_loader.exec_module(river3)


def seg(seg_type: int, data: bytes) -> bytes:
    return struct.pack("<HB", seg_type, len(data)) + data


def make_response(segments: bytes, seq: int) -> bytes:
    """River の応答フレームを組み立てる (ヘッダー + 22 バイトの前置き + セグメント + CRC)。"""
    body = bytearray(river3.METRICS_OFFSET - river3.HEADER_LEN) + segments
    struct.pack_into("<I", body, 6 - river3.HEADER_LEN, seq)
    var_len = river3.HEADER_LEN + len(body) + 2 - river3.BASE_LEN
    frame = struct.pack("<HH", river3.START, var_len) + bytes(body)
    key = seq & 0xFF
    frame = frame[: river3.OBFUSCATION_OFFSET] + bytes(b ^ key for b in frame[river3.OBFUSCATION_OFFSET :])
    return frame + struct.pack("<H", river3.crc16_arc(frame))


def test_crc16_arc_known_vector():
    # CRC-16/ARC の標準チェック値
    assert river3.crc16_arc(b"123456789") == 0xBB3D


def test_build_request_matches_r3pcomms_layout():
    req = river3.build_request(river3.QUERY_METRICS, seq=5)
    assert req[:2] == struct.pack("<H", river3.START)
    body = bytes.fromhex(river3.QUERY_METRICS)
    assert struct.unpack_from("<H", req, 2)[0] == len(body) - river3.OVERHEAD_LEN
    assert struct.unpack_from("<I", req, 6)[0] == 5
    # CRC 込みで計算すると 0 になる (CRC-16/ARC の性質)
    assert river3.crc16_arc(req) == 0


@pytest.mark.parametrize("seq", [0, 7, 0x1FF])
def test_parse_metrics_roundtrip(seq):
    segments = (
        seg(3, struct.pack("<I", 12800))
        + seg(4, bytes([24, 26, 25, 30]))
        + seg(12, struct.pack("<f", 42.75))
        + seg(9, struct.pack("<f", 0.0))
        + seg(14, struct.pack("<f", -12.5))
        + seg(18, struct.pack("<f", -0.0))
        + seg(23, struct.pack("<HH", 416, 0))
        + seg(22, b"R631XXXXXXXXXXXX")  # シリアル番号は出力に含めない
        + seg(99, b"\x01\x02\x03\x04")  # 未知のセグメントは読み飛ばす
    )
    frame = make_response(segments, seq)
    assert river3.crc16_arc(frame) == 0
    fields = river3.parse_metrics(frame[:-2])
    assert fields == {
        "design_capacity_mah": 12800,
        "battery_temp_c": 26,
        "max_temp_c": 30,
        "solar_in_w": 42.75,
        "ac_in_w": 0.0,
        "ac_out_w": 12.5,
        "usbc_out_w": 0.0,
        "charge_remaining_min": 416,
    }


def test_not_charging_marker_is_skipped():
    frame = make_response(seg(23, bytes.fromhex("33170000")), seq=1)
    assert "charge_remaining_min" not in river3.parse_metrics(frame[:-2])


def test_truncated_segment_is_ignored():
    frame = make_response(seg(12, struct.pack("<f", 10.0)) + b"\x0c\x00\x04\x00", seq=2)
    assert river3.parse_metrics(frame[:-2]) == {"solar_in_w": 10.0}


def test_line_protocol_types():
    line = river3.to_line_protocol({"solar_in_w": 42.0, "battery_temp_c": 25}, "river3plus")
    assert line == "power_station,model=river3plus battery_temp_c=25i,solar_in_w=42.0"
