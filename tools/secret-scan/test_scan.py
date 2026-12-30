"""scan.sh と pre-push フックを、本物の gitleaks と一時リポジトリで確かめる。

    uv run --no-project --with pytest pytest tools/secret-scan

このファイルが検査に引っかからないように、ダミーの秘密は実行時に組み立てる。
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FAKE = "sakura" + "balcony"


def wifi(value, quote='"'):
    return f"wifi_password = {quote}{value}{quote}\n"


WIFI = wifi(FAKE)


def sh(cwd, *args, **kw):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, **kw)


def git(cwd, *args):
    r = sh(cwd, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for name in (".gitleaks.toml", ".githooks/pre-push", "tools/secret-scan/scan.sh"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, repo / name)
    commit(repo, "README.md", "hello\n")
    return repo


def scan(repo, *args, **kw):
    return sh(repo, "tools/secret-scan/scan.sh", *args, **kw)


def assert_found(r):
    assert r.returncode == 1, r.stdout + r.stderr
    assert FAKE not in r.stdout + r.stderr


@pytest.mark.parametrize(
    "name, text, rule",
    [
        ("cfg.toml", WIFI, "farmverse-quoted-secret"),
        ("app.env", f"GRAFANA_ADMIN_PASSWORD={FAKE}\n", "farmverse-env-secret"),
        ("app.json", f'{{"INFLUXDB_TOKEN": "{FAKE}"}}\n', "farmverse-quoted-secret"),
        ("dollar.toml", wifi("$Ecret-" + FAKE), "farmverse-quoted-secret"),
        ("your.toml", wifi("your-" + FAKE), "farmverse-quoted-secret"),
        ("default.env", f"WIFI_PASSWORD=${{WIFI_PASSWORD:-{FAKE}}}\n", "farmverse-env-secret"),
        ("config.rs", f'    #[default("{FAKE}")]\n    wifi_password: &\'static str,\n', "farmverse-rust-default-secret"),
        ("const.rs", f'const WIFI_PASSWORD: &str = "{FAKE}";\n', "farmverse-quoted-secret"),
        ("config.h", f'#define WIFI_PASSWORD "{FAKE}"\n', "farmverse-define-secret"),
        ("app.service", f"Environment=INFLUXDB_TOKEN={FAKE}\n", "farmverse-env-secret"),
        ("apostrophe.toml", wifi("Ab's-" + FAKE), "farmverse-quoted-secret"),
        ("single.toml", wifi('Ab"s-' + FAKE, "'"), "farmverse-single-quoted-secret"),
        ("comment.rs", f'#[default("{FAKE}")] // home\n    wifi_password: &str,\n', "farmverse-rust-default-secret"),
        ("suffix.toml", f'wifi_password_home = "{FAKE}"\n', "farmverse-quoted-secret"),
        ("compose.yaml", f"environment:\n  GRAFANA_ADMIN_PASSWORD: {FAKE}\n", "farmverse-yaml-secret"),
        ("list.yml", "environment:\n  - INFLUXDB_TOKEN" + "=" + FAKE + "\n", "farmverse-env-secret"),
        ("comment.env", "# WIFI_PASSWORD" + "=" + FAKE + "\n", "farmverse-env-secret"),
        ("run.md", f"docker run -e INFLUX_TOKEN={FAKE} image\n", "farmverse-env-secret"),
        ("allowed.toml", WIFI.rstrip() + "  # gitleaks:" + "allow\n", "farmverse-quoted-secret"),
        ("quoted-list.yml", f'environment:\n  - "INFLUXDB_TOKEN={FAKE}"\n', "farmverse-env-secret"),
    ],
)
def test_fake_secret_is_found_without_printing_it(repo, name, text, rule):
    commit(repo, name, text)
    for r in (scan(repo, "tree"), scan(repo, "commits", "HEAD~1..HEAD")):
        assert_found(r)
        assert rule in r.stdout


def test_two_secrets_on_one_line_are_not_printed(repo):
    values = ["sakura" + "balcony", "momiji" + "veranda"]
    commit(repo, "two.json", f'{{"WIFI_PASSWORD": "{values[0]}", "INFLUXDB_TOKEN": "{values[1]}"}}\n')
    for r in (scan(repo, "tree"), scan(repo, "commits", "HEAD~1..HEAD")):
        assert r.returncode == 1, r.stdout + r.stderr
        assert "two.json" in r.stdout
        for part in ("sakura", "balcony", "momiji", "veranda"):
            assert part not in r.stdout + r.stderr


def test_every_leaked_version_is_listed(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "a.toml", WIFI)
    commit(repo, "a.toml", "\n")
    commit(repo, "a.toml", "# x\n")
    commit(repo, "b.toml", WIFI)
    commit(repo, "b.toml", "\n")
    # b.toml の秘密の版が、a.toml の秘密の版より後の層になるようにする
    commit(repo, "b.toml", wifi(FAKE + "2"))
    r = scan(repo, "commits", f"{base}..HEAD")
    assert_found(r)
    assert "a.toml" in r.stdout and "b.toml" in r.stdout
    assert r.stdout.count("RuleID:") >= 3


def test_placeholders_pass(repo):
    commit(
        repo,
        "example.env",
        "PASSWORD=***YOUR PASSWORD***\nINFLUX_TOKEN=${INFLUX_TOKEN:-}\n"
        'wifi_password = "your_wifi_password"\ntoken = "<your token>"\n',
    )
    r = scan(repo, "tree")
    assert r.returncode == 0, r.stdout + r.stderr


def test_yaml_references_pass(repo):
    commit(
        repo,
        "compose.yaml",
        "environment:\n  INFLUX_TOKEN: ${INFLUX_TOKEN:?}\n"
        "  - GRAFANA_INFLUX_TOKEN=" "${GRAFANA_INFLUX_TOKEN:-}" "\n",
    )
    r = scan(repo, "tree")
    assert r.returncode == 0, r.stdout + r.stderr


def test_copy_failure_is_not_reported_as_a_finding(repo):
    (repo / "README.md").chmod(0)
    assert scan(repo, "tree").returncode == 2


def test_untracked_files_are_not_read(repo):
    (repo / ".env").write_text(f"PASSWORD={FAKE}\n")
    assert scan(repo, "tree").returncode == 0


def test_secret_removed_in_a_later_commit_is_still_found(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "cfg.toml", WIFI)
    commit(repo, "cfg.toml", "\n")
    assert_found(scan(repo, "commits", f"{base}..HEAD"))


def test_secret_added_while_merging_is_found(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "side")
    commit(repo, "side.txt", "side\n")
    git(repo, "checkout", "-q", "main")
    commit(repo, "main.txt", "main\n")
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "side")
    (repo / "cfg.toml").write_text(WIFI)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "merge")
    assert_found(scan(repo, "commits", f"{base}..HEAD"))


def test_value_only_change_under_existing_key_stops_the_push(repo, tmp_path):
    """項目名の行は変えず、`#[default("")]` の値だけを書き換えた場合。"""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "config", "core.hooksPath", ".githooks")
    commit(repo, "config.rs", '#[default("")]\n    wifi_password: &\'static str,\n')
    git(repo, "push", "-q", "origin", "main")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "config.rs", f'#[default("{FAKE}")]\n    wifi_password: &\'static str,\n')
    r = sh(repo, "git", "push", "origin", "main")
    assert r.returncode != 0
    assert "farmverse-rust-default-secret" in r.stdout
    assert FAKE not in r.stdout + r.stderr
    # あとのコミットで消しても、途中の版を見つける
    commit(repo, "config.rs", '#[default("")]\n    wifi_password: &\'static str,\n')
    assert_found(scan(repo, "commits", f"{base}..HEAD"))


def test_non_ascii_file_name(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "設定 メモ.toml", WIFI)
    assert_found(scan(repo, "commits", f"{base}..HEAD"))


def test_bad_range_fails(repo):
    assert scan(repo, "commits", "no-such-rev..HEAD").returncode == 2


def test_broken_config_is_not_success(repo):
    (repo / ".gitleaks.toml").write_text("[[[")
    assert scan(repo, "commits", "HEAD").returncode == 2
    assert scan(repo, "tree").returncode == 2


def test_tampered_download_fails(repo, tmp_path):
    cache = tmp_path / "cache"
    env = {**os.environ, "XDG_CACHE_HOME": str(cache)}
    assert scan(repo, "tree", env=env).returncode == 0
    next(cache.rglob("gitleaks.tar.gz")).write_bytes(b"broken")
    assert scan(repo, "tree", env=env).returncode == 2


@pytest.mark.parametrize("branch", ["main", "new-branch"])
def test_pre_push_stops_the_push(repo, tmp_path, branch):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "config", "core.hooksPath", ".githooks")
    git(repo, "push", "-q", "origin", "main")
    if branch != "main":
        git(repo, "checkout", "-qb", branch)
    commit(repo, "cfg.toml", WIFI)
    before = git(remote, "for-each-ref")
    r = sh(repo, "git", "push", "origin", branch)
    assert r.returncode != 0
    assert FAKE not in r.stdout + r.stderr
    assert git(remote, "for-each-ref") == before
