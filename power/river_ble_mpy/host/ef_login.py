# /// script
# requires-python = ">=3.13"
# dependencies = ["aiohttp"]
# ///
"""EcoFlow アカウントにログインして User ID だけを取得し、ファイルに保存する。

- メールとパスワードは対話で入力 (パスワードは画面に表示しない)
- 保存するのは User ID だけ (パーミッション 600)。メール・パスワードは保存しない
- 通信先は ha-ef-ble の login.py と同じ https://<region>.ecoflow.com/auth/login だけ
"""
import asyncio
import getpass
import importlib.util
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LOGIN_PY = HERE.parent / ".ha-ef-ble/custom_components/ef_ble/eflib/login.py"
OUT = HERE.parent / "ecoflow_user_id"

# eflib パッケージ全体 (bleak など) を読み込まないよう、login.py だけを直接読む
spec = importlib.util.spec_from_file_location("ef_login_mod", LOGIN_PY)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import aiohttp


async def main() -> int:
    email = input("EcoFlow のメールアドレス: ").strip()
    password = getpass.getpass("パスワード (表示されません): ")
    region = input("リージョン [auto/api/api-a/api-e/api-j] (Enter で auto): ").strip() or "auto"
    async with aiohttp.ClientSession() as s:
        r = await mod.EcoFlowLogin(s).login(email, password, region)
    del password
    if r.error:
        print("失敗:", r.error)
        print("auto で失敗したら api-a (アジア) や api-j も試してください")
        return 1
    fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(r.user_id)
    print(f"User ID を保存しました: {OUT} (末尾 4 桁 …{r.user_id[-4:]})")
    return 0


sys.exit(asyncio.run(main()))
