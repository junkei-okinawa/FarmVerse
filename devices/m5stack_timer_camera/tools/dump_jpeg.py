"""シリアルログから base64 の JPEG を取り出して保存する。

使い方:
    python3 tools/dump_jpeg.py <シリアルログ> <出力先.jpg>

ファームウェアが出力する次の範囲をデコードする:
    -----BEGIN JPEG <幅>x<高さ> <バイト数>-----
    ...base64...
    -----END JPEG-----
"""

import base64
import re
import sys

BEGIN = re.compile(r"-----BEGIN JPEG (\d+)x(\d+) (\d+)-----")
B64_LINE = re.compile(r"^[A-Za-z0-9+/=]+$")


def main() -> int:
    log_path, out_path = sys.argv[1], sys.argv[2]
    with open(log_path, encoding="utf-8", errors="replace") as f:
        lines = [line.strip() for line in f]

    begin_idx = next((i for i, line in enumerate(lines) if BEGIN.search(line)), None)
    if begin_idx is None:
        print("BEGIN マーカーが見つかりません", file=sys.stderr)
        return 1
    width, height, expected = map(int, BEGIN.search(lines[begin_idx]).groups())

    payload = []
    for line in lines[begin_idx + 1 :]:
        if line.startswith("-----END JPEG"):
            break
        if not line:  # シリアルの CRLF 由来の空行
            continue
        if not B64_LINE.match(line):
            print(f"base64 以外の行を検出: {line[:60]!r}", file=sys.stderr)
            return 1
        payload.append(line)
    else:
        print("END マーカーが見つかりません", file=sys.stderr)
        return 1

    data = base64.b64decode("".join(payload))
    with open(out_path, "wb") as f:
        f.write(data)

    ok = len(data) == expected and data[:2] == b"\xff\xd8" and data[-2:] == b"\xff\xd9"
    print(f"{width}x{height} {len(data)}/{expected} bytes -> {out_path} ({'OK' if ok else 'NG'})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
