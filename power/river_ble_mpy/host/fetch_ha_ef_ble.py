# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""rabits/ha-ef-ble を固定したコミットで取得し、鍵テーブルを device/keydata.bin に書き出す。

- 取得先: river_ble_mpy/.ha-ef-ble/ (git 管理外)
- keydata.bin は EcoFlow のアプリ由来のデータなので、このリポジトリには含めない
  (公開リポジトリに複製を置かないため。取り出したファイルも git 管理外)
- host/ の検証スクリプト・PC 用ツールも .ha-ef-ble/ の eflib を使う

使い方: uv run --script host/fetch_ha_ef_ble.py
"""
import hashlib
import importlib.util
import pathlib
import subprocess
import sys

REPO = "https://github.com/rabits/ha-ef-ble.git"
COMMIT = "f5455a4a12d3686d3a4d0311920bbee97ecbf9d2"  # 2026-12-08, v1.3.3
KEYDATA_SHA256 = "3d1ba59b40c46bc86ba35fa231a3db196b448bbdfb1635c88ddd42f24abd4b2a"

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEST = ROOT / ".ha-ef-ble"
OUT = ROOT / "device" / "keydata.bin"


def git(*args: str) -> None:
    subprocess.run(["git", "-C", str(DEST), *args], check=True)


def main() -> int:
    if not (DEST / ".git").exists():
        DEST.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
        git("remote", "add", "origin", REPO)
    git("fetch", "-q", "--depth", "1", "origin", COMMIT)
    git("checkout", "-q", "--detach", COMMIT)

    # keydata.py は base64 の定数だけを持つモジュール。パッケージ全体は読み込まない
    path = DEST / "custom_components/ef_ble/eflib/keydata.py"
    spec = importlib.util.spec_from_file_location("ef_keydata", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    data: bytes = mod._data

    digest = hashlib.sha256(data).hexdigest()
    if digest != KEYDATA_SHA256:
        print(f"keydata の SHA-256 が想定と違います: {digest}", file=sys.stderr)
        return 1
    OUT.write_bytes(data)
    print(f"{OUT} に書き出しました ({len(data)} バイト, sha256 {digest[:16]}…)")
    return 0


sys.exit(main())
