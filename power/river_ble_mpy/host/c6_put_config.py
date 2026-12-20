# /// script
# requires-python = ">=3.13"
# dependencies = ["mpremote"]
# ///
"""C6 に Wi-Fi・Tapo の設定ファイルを書き込む (対話で入力。PC 側にファイルを残さない)。

  uv run --script host/c6_put_config.py wifi  [--port /dev/cu.usbmodem101]
      → C6 の /wifi.json  {"ssid", "password"}
  uv run --script host/c6_put_config.py tapo  [--port ...]
      → C6 の /tapo.json  {"host", "auth_hash"}
        auth_hash = SHA256(SHA1(メール) + SHA1(パスワード))。Tapo のパスワードは C6 に置かない

入力した値は画面に表示しない (パスワードは getpass)。
"""
import argparse
import getpass
import hashlib
import json
import os
import subprocess
import tempfile


def tapo_auth_hash(email: str, password: str) -> str:
    sha1 = lambda s: hashlib.sha1(s.encode()).digest()
    return hashlib.sha256(sha1(email) + sha1(password)).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["wifi", "tapo"])
    ap.add_argument("--port", default="/dev/cu.usbmodem101")
    a = ap.parse_args()

    if a.kind == "wifi":
        ssid = input("Wi-Fi の SSID (2.4GHz): ").strip()
        cfg = {"ssid": ssid, "password": getpass.getpass("Wi-Fi のパスワード (表示されません): ")}
        dest = "/wifi.json"
    else:
        host = input("プラグの IP アドレス [192.168.0.25]: ").strip() or "192.168.0.25"
        email = input("Tapo のメールアドレス: ").strip()
        pw = getpass.getpass("Tapo のパスワード (表示されません): ")
        cfg = {"host": host, "auth_hash": tapo_auth_hash(email, pw)}
        del pw
        dest = "/tapo.json"

    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(cfg, f)
        subprocess.run(["mpremote", "connect", a.port, "cp", path, ":" + dest],
                       check=True, stdout=subprocess.DEVNULL)
    finally:
        os.remove(path)
    print(f"C6 の {dest} に書き込みました (PC 側の一時ファイルは削除済み)")
    return 0


raise SystemExit(main())
