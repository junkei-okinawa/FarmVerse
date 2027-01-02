"""farmverse-backup と farmverse-restore-test を、本物の InfluxDB と gpg で確かめる。

docker だけをダミーのコマンドにする (compose exec / cp を、手元の influx と cp に置き換える)。
ThinkPad の実機、本物の docker と Grafana では未確認。

    FV_TEST_INFLUXD=/path/to/influxd FV_TEST_INFLUX=/path/to/influx \\
      uv run --no-project --with pytest pytest deploy/host/tests/test_backup.py
"""

import fcntl
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

HOST = Path(__file__).resolve().parent.parent
RULES = HOST.parent.parent / "server/grafana/provisioning/alerting/backup-rules.yaml"
INFLUXD = os.environ.get("FV_TEST_INFLUXD")
INFLUX = os.environ.get("FV_TEST_INFLUX")
pytestmark = pytest.mark.skipif(
    not (INFLUXD and INFLUX and shutil.which("gpg")),
    reason="FV_TEST_INFLUXD と FV_TEST_INFLUX、gpg が必要",
)
TOKEN = "test_token"

FAKE_DOCKER = r'''#!%(python)s
import os, shutil, subprocess, sys
ROOT = %(root)r
args = sys.argv[1:]
inside = lambda p: ROOT + "/container" + p if p.startswith("/tmp/farmverse-") else p
if args[:2] == ["volume", "inspect"]:
    print(ROOT + "/volumes/" + args[-1].split("_", 1)[1]); sys.exit(0)
assert args[0] == "compose", args
rest = args[1:]
while rest[0] in ("--env-file", "-f"):
    rest = rest[2:]
if rest[0] == "cp":
    src, dst = [inside(a.removeprefix("influxdb:")) for a in rest[1:]]
    shutil.copytree(src.removesuffix("/."), dst, dirs_exist_ok=True); sys.exit(0)
assert rest[0] == "exec", rest
rest = rest[rest.index("influxdb") + 1:]
if rest[0] == "rm":
    shutil.rmtree(inside(rest[-1]), ignore_errors=True); sys.exit(0)
assert rest[0] == "influx", rest
os.makedirs(ROOT + "/container/tmp", exist_ok=True)
sys.exit(subprocess.call([%(influx)r, *map(inside, rest[1:])]))
'''


# flock -n <fd> と flock -w <秒> <fd> だけを持つ代わりのコマンド
FAKE_FLOCK = '''#!%s
import fcntl, sys, time
fd = int(sys.argv[-1])
deadline = time.time() + (float(sys.argv[2]) if sys.argv[1] == "-w" else 0)
while True:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); sys.exit(0)
    except BlockingIOError:
        if time.time() >= deadline:
            sys.exit(1)
        time.sleep(0.1)
'''


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Env:
    def __init__(self, root: Path):
        self.root = root
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.environ = {
            **os.environ,
            "INFLUX_HOST": self.url,
            "INFLUX_CONFIGS_PATH": str(root / "influx-configs"),
        }
        self.backups = root / "var/backups/farmverse/stg"

    def influx(self, *args: str) -> str:
        r = subprocess.run(
            [INFLUX, *args], capture_output=True, text=True,
            env={**self.environ, "INFLUX_TOKEN": TOKEN},
        )
        assert r.returncode == 0, r.stderr
        return r.stdout

    def run(self, name: str, *args: str):
        return subprocess.run(
            ["bash", str(self.root / name), *args], capture_output=True, text=True, env=self.environ
        )

    def generations(self) -> list[Path]:
        return sorted(self.backups.glob("2*"))

    def successes(self) -> str:
        return self.influx(
            "query", "--org", "agri", "--raw",
            'from(bucket:"balcony") |> range(start:-1h) |> filter(fn:(r)=>r._measurement=="farmverse_backup")',
        ).count("farmverse_backup")


@pytest.fixture
def env():
    root = Path(tempfile.mkdtemp(prefix="fvb-")).resolve()
    e = Env(root)
    for d in ("bin", "etc/farmverse", "usr/local/lib/farmverse/stack/stg/deploy",
              "volumes/influxdb-data", "volumes/grafana-data", "images/cam1", "gnupg"):
        (root / d).mkdir(parents=True)
    (root / "gnupg").chmod(0o700)

    bin_dir = root / "bin"
    (bin_dir / "docker").write_text(
        FAKE_DOCKER % {"python": sys.executable, "root": str(root), "influx": INFLUX}
    )
    (bin_dir / "flock").write_text(
        FAKE_FLOCK % sys.executable
    )
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    (bin_dir / "gpg").symlink_to(shutil.which("gpg"))

    for name in ("farmverse-backup", "farmverse-restore-test", "lib.sh", "backup-lib.sh"):
        text = (HOST / name).read_text()
        for old in ("/etc/farmverse", "/usr/local/lib/farmverse", "/var/backups/farmverse"):
            text = text.replace(f'"{old}', f'"{root}{old}')
        text = text.replace("export PATH=", f"export PATH={bin_dir}:")
        text = text.replace("flock -w 3600", "flock -w 1")
        text = text.replace("MARGIN_KB=$((2 * 1024 * 1024))", "MARGIN_KB=1024")
        target = root / ("usr/local/lib/farmverse" if name.endswith(".sh") else ".") / name
        target.write_text(text)

    etc = root / "etc/farmverse"
    (etc / "stg.env").write_text(
        f"INFLUXDB_ORG=agri\nINFLUXDB_BUCKET=balcony\nFV_IMAGE_DIR={root}/images\n"
    )
    (etc / "stg.secrets.env").write_text(f"INFLUX_ADMIN_TOKEN={TOKEN}\n")
    (root / "usr/local/lib/farmverse/stack/stg/deploy/compose.yaml").write_text("")

    gpg = ["gpg", "--homedir", str(root / "gnupg"), "--batch", "--quiet"]
    subprocess.run(
        [*gpg, "--passphrase", "", "--quick-gen-key", "test@example.invalid", "default", "default", "never"],
        check=True, capture_output=True,
    )
    subprocess.run(
        [*gpg, "--armor", "--output", str(etc / "backup-pubkey.asc"), "--export", "test@example.invalid"],
        check=True,
    )

    subprocess.run(
        [sys.executable, "-c",
         "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('create table t(x)'); c.commit()",
         str(root / "volumes/grafana-data/grafana.db")],
        check=True,
    )
    (root / "images/cam1/a.jpg").write_bytes(b"a" * 100)
    (root / "images/streaming_temp").mkdir()
    (root / "images/streaming_temp/stream_x.tmp").write_bytes(b"x")

    server = subprocess.Popen(
        [INFLUXD, "--bolt-path", str(root / "influxd.bolt"), "--sqlite-path", str(root / "influxd.sqlite"),
         "--engine-path", str(root / "engine"), "--http-bind-address", f"127.0.0.1:{e.port}",
         "--reporting-disabled"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(f"{e.url}/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        e.influx("setup", "--host", e.url, "--username", "admin", "--password", "test-password-1",
                 "--org", "agri", "--bucket", "balcony", "--token", TOKEN, "--force")
        now = int(time.time())
        # 型の違う項目とタグを混ぜる
        for i in range(3):
            e.influx("write", "--org", "agri", "--bucket", "balcony", "--precision", "s",
                     f'data,mac=a temperature={20 + i}.5,expected_silence_s={600 + i}i,note="x" {now - 100 + i}')
        e.influx("write", "--org", "agri", "--bucket", "balcony", "--precision", "s",
                 f"floor,mac=b humidity=50i {now - 50}")
        yield e
    finally:
        server.terminate()
        server.wait(timeout=30)
        subprocess.run(["gpgconf", "--homedir", str(root / "gnupg"), "--kill", "all"], check=False)
        shutil.rmtree(root, ignore_errors=True)


def manifest(gen: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in (gen / "manifest").read_text().splitlines())


def test_backup_and_restore(env):
    r = env.run("farmverse-backup", "stg")
    assert r.returncode == 0, r.stderr
    [gen] = env.generations()
    assert manifest(gen)["COUNT"] == "10"
    assert manifest(gen)["IMAGE_FILES"] == "1"
    assert not (gen / "images/streaming_temp").exists()
    assert env.backups.stat().st_mode & 0o077 == 0
    assert env.successes()

    plain = env.root / "etc.tar"
    subprocess.run(
        ["gpg", "--homedir", str(env.root / "gnupg"), "--batch", "--quiet",
         "--output", str(plain), "--decrypt", str(gen / "etc.tar.gpg")], check=True,
    )
    with tarfile.open(plain) as tar:
        assert "farmverse/stg.secrets.env" in tar.getnames()
    assert TOKEN.encode() not in (gen / "etc.tar.gpg").read_bytes()

    r = env.run("farmverse-restore-test", "stg")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "[NG]" not in r.stdout
    names = env.influx("bucket", "list", "--org", "agri")
    assert "restore-test" not in names and "balcony" in names
    assert not list((env.root / "container/tmp").glob("farmverse-*"))


def test_restore_test_detects_missing_data(env):
    assert env.run("farmverse-backup", "stg").returncode == 0
    path = env.generations()[0] / "manifest"
    path.write_text(path.read_text().replace("COUNT=10", "COUNT=11"))
    r = env.run("farmverse-restore-test", "stg")
    assert r.returncode == 1
    assert "[NG] 件数" in r.stdout
    assert "restore-test" not in env.influx("bucket", "list", "--org", "agri")


def test_restore_test_fails_on_empty_data(env):
    env.influx("bucket", "delete", "--org", "agri", "--name", "balcony")
    env.influx("bucket", "create", "--org", "agri", "--name", "balcony")
    assert env.run("farmverse-backup", "stg").returncode == 0
    r = env.run("farmverse-restore-test", "stg")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "件数が 0" in r.stdout


@pytest.mark.parametrize("script", ["farmverse-backup", "farmverse-restore-test"])
def test_waits_for_the_shared_disk_lock(env, script):
    assert env.run("farmverse-backup", "stg").returncode == 0
    before = env.generations()
    with open(env.backups.parent / ".lock", "w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        time.sleep(1.1)
        r = env.run(script, "stg")
    assert r.returncode == 1
    assert "1 時間以上" in r.stderr
    assert env.generations() == before


def test_second_run_links_images_and_keeps_seven(env):
    assert env.run("farmverse-backup", "stg").returncode == 0
    for day in range(1, 8):
        (env.backups / f"2000010{day}T000000Z/images").mkdir(parents=True)
    time.sleep(1.1)
    r = env.run("farmverse-backup", "stg")
    assert r.returncode == 0, r.stderr
    gens = env.generations()
    assert len(gens) == 7
    assert (gens[-1] / "images/cam1/a.jpg").stat().st_ino == (gens[-2] / "images/cam1/a.jpg").stat().st_ino


@pytest.mark.parametrize("breakage", ["pubkey", "token", "space"])
def test_failure_keeps_previous_and_records_nothing(env, breakage):
    assert env.run("farmverse-backup", "stg").returncode == 0
    before, successes = env.generations(), env.successes()
    if breakage == "pubkey":
        (env.root / "etc/farmverse/backup-pubkey.asc").write_text("broken")
    elif breakage == "token":
        (env.root / "etc/farmverse/stg.secrets.env").write_text("INFLUX_ADMIN_TOKEN=wrong\n")
    else:
        df = env.root / "bin/df"
        df.write_text("#!/bin/sh\necho h\necho 'd 1 1 0 100% /'\n")
        df.chmod(0o755)
    time.sleep(1.1)
    r = env.run("farmverse-backup", "stg")
    assert r.returncode != 0
    assert env.generations() == before
    assert not list(env.backups.glob("*.partial"))
    assert env.successes() == successes


@pytest.mark.parametrize("code,ok", [(24, True), (23, False)])
def test_rsync_vanished_file_is_not_a_failure(env, code, ok):
    fake = env.root / "bin/rsync"
    fake.write_text(f"#!/bin/sh\nexit {code}\n")
    fake.chmod(0o755)
    r = env.run("farmverse-backup", "stg")
    assert (r.returncode == 0) is ok, r.stderr
    assert len(env.generations()) == int(ok)


def test_restore_test_stops_when_disk_is_short(env):
    assert env.run("farmverse-backup", "stg").returncode == 0
    df = env.root / "bin/df"
    df.write_text("#!/bin/sh\necho h\necho 'd 1 1 0 100% /'\n")
    df.chmod(0o755)
    r = env.run("farmverse-restore-test", "stg")
    assert r.returncode == 1
    assert "空き容量" in r.stderr
    assert "復元" not in r.stdout


def test_alert_query_sees_the_success_record(env):
    text = RULES.read_text()
    block = text.split("query: |\n", 1)[1].split("- refId: B", 1)[0]
    query = "\n".join(line.strip() for line in block.splitlines() if not line.strip().startswith("//"))
    assert "farmverse_backup" not in env.influx("query", "--org", "agri", "--raw", query)
    assert env.influx("query", "--org", "agri", "--raw", query).strip() == ""
    assert env.run("farmverse-backup", "stg").returncode == 0
    assert env.influx("query", "--org", "agri", "--raw", query).strip() != ""
