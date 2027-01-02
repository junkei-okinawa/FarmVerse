"""deploy/host のシェルスクリプトのテスト。root の操作はダミーのコマンドに置き換える (実機では未確認)。"""

import io
import subprocess
import tarfile
from pathlib import Path

import pytest

HOST = Path(__file__).resolve().parent.parent


def lib(tmp_path: Path, command: str) -> str:
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail; . "{HOST}/lib.sh"; {command}'],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    ).stdout


def test_set_env_value_keeps_symbols_and_mode(tmp_path):
    env = tmp_path / "a.env"
    env.write_text("A=1\nTOKEN=\nTOKEN_OTHER=x\n")
    env.chmod(0o600)
    lib(tmp_path, r"""set_env_value a.env TOKEN 'a&b|c\d=='""")
    assert env.read_text() == "A=1\nTOKEN=a&b|c\\d==\nTOKEN_OTHER=x\n"
    assert env.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.iterdir()) == [env]


def test_get_value_does_not_execute(tmp_path):
    (tmp_path / "a.env").write_text('URL="$(touch pwned)"\n')
    assert lib(tmp_path, "get_value a.env URL") == "$(touch pwned)"
    assert not (tmp_path / "pwned").exists()


def test_append_missing_keys_skips_compose_profiles(tmp_path):
    (tmp_path / "a.env").write_text("A=keep\n")
    (tmp_path / "a.example").write_text("A=new\nB=2\nCOMPOSE_PROFILES=host-metrics\n")
    lib(tmp_path, "append_missing_keys a.env a.example")
    assert (tmp_path / "a.env").read_text() == "A=keep\nB=2\n"


def test_write_delete_rules_covers_every_rule(tmp_path):
    rules = HOST.parent.parent / "server/grafana/provisioning/alerting/host-rules.yaml"
    lib(tmp_path, f'write_delete_rules "{rules}" out.yaml')
    out = (tmp_path / "out.yaml").read_text()
    assert "deleteRules:" in out
    for uid in ("ac-power-lost", "battery-low", "power-station-low"):
        assert f"uid: farmverse-host-{uid}\n" in out


@pytest.fixture
def fake_deploy(tmp_path):
    """farmverse-deploy の置き場所を tmp に変え、root の操作をダミーのコマンドにする。"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in ("docker", "uv", "farmverse-ctl", "systemctl"):
        fake = bin_dir / name
        fake.write_text(f'#!/bin/bash\necho "{name} $*" >> "{log}"\n')
        fake.chmod(0o755)
    (bin_dir / "runuser").write_text('#!/bin/bash\nshift 3\nexec "$@"\n')
    (bin_dir / "runuser").chmod(0o755)

    script = (HOST / "farmverse-deploy").read_text()
    for old in ("/var/lib/", "/opt/farmverse/", "/usr/local/lib/farmverse/", "/etc/farmverse/"):
        script = script.replace(f'"{old}', f'"{tmp_path}{old}')
    script = script.replace("export PATH=", f"export PATH={bin_dir}:")
    target = tmp_path / "farmverse-deploy"
    target.write_text(script)
    for path in ("var/lib/fv-stg", "opt/farmverse/stg", "etc/farmverse",
                 "usr/local/lib/farmverse/stack/stg/deploy"):
        (tmp_path / path).mkdir(parents=True)
    for path in ("etc/farmverse/stg.env", "etc/farmverse/stg.secrets.env",
                 "usr/local/lib/farmverse/stack/stg/deploy/compose.yaml"):
        (tmp_path / path).write_text("")

    def run(stdin: bytes, *args: str):
        return subprocess.run(["bash", str(target), *args], input=stdin, capture_output=True)

    return tmp_path, run


def tar_of(*names: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name in names:
            tar.addfile(tarfile.TarInfo(name), io.BytesIO(b""))
    return buf.getvalue()


def test_deploy_replaces_app_dir(fake_deploy):
    root, run = fake_deploy
    app = root / "opt/farmverse/stg"
    (app / "old.txt").write_text("")
    result = run(tar_of("server/sensor_data_reciver/uv.lock"), "stg", "v1 abc")
    assert result.returncode == 0, result.stderr
    assert not (app / "old.txt").exists()
    assert (app / "REVISION").read_text() == "v1 abc\n"
    assert "farmverse-ctl restart stg" in (root / "calls.log").read_text()


@pytest.mark.parametrize("stdin", [b"", b"broken", tar_of("README.md")])
def test_deploy_keeps_app_dir_on_bad_input(fake_deploy, stdin):
    root, run = fake_deploy
    old = root / "opt/farmverse/stg/old.txt"
    old.write_text("")
    assert run(stdin, "stg", "v1").returncode != 0
    assert old.exists()
    assert not (root / "calls.log").exists()


@pytest.mark.parametrize("args", [("dev", "v1"), ("stg",), ("stg", "v1; id"), ("../x", "v1")])
def test_deploy_rejects_bad_arguments(fake_deploy, args):
    _, run = fake_deploy
    assert run(b"", *args).returncode == 2
