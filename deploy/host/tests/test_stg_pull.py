"""farmverse-stg-pull のテスト。git は実物、root の操作と Slack はダミーのコマンドに置き換える (実機では未確認)。"""

import subprocess
from pathlib import Path

import pytest

HOST = Path(__file__).resolve().parent.parent


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


class Host:
    def __init__(self, root: Path):
        self.root = root
        self.state = root / "state"
        self.origin = root / "origin"
        self.bin = root / "bin"
        self.bin.mkdir()
        self.command("runuser", 'shift 3\nexec "$@"')
        # env -i は PATH を引き継ぐので、ダミーのコマンドはそのまま使われる
        self.command("timeout", 'shift 3\nexec "$@"')
        self.command("sleep", "exit 0")
        self.command("systemctl", f'[[ "$1" == show ]] && cat "{root}/units" 2>/dev/null\n'
                                  f'[[ "$1" == is-active && -f "{root}/down" ]] && exit 3\nexit 0')
        self.command("curl", f'[[ -f "{root}/slack_down" ]] && exit 22\ncat >> "{root}/slack"')
        self.command("farmverse-deploy", f'tar -t > "{root}/tar"\necho "$*" >> "{root}/deploys"\n'
                                         f'[[ ! -f "{root}/deploy_fails" ]]')
        subprocess.run(["git", "init", "--quiet", "-b", "staging", str(self.origin)], check=True)
        self.commit("a.txt")
        (root / "stg-pull.env").write_text("SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T/B/x\n")
        (root / "fetch").mkdir()

        script = (HOST / "farmverse-stg-pull").read_text()
        for old, new in (
            ("https://github.com/junkei-okinawa/FarmVerse.git", str(self.origin)),
            ('"/var/lib/fv-fetch"', f'"{root}/fetch"'),
            ('"/var/lib/farmverse-stg-pull"', f'"{self.state}"'),
            ('"/etc/farmverse/stg-pull.env"', f'"{root}/stg-pull.env"'),
            ('"/usr/local/lib/farmverse/lib.sh"', f'"{HOST}/lib.sh"'),
            ("export PATH=", f"export PATH={self.bin}:"),
        ):
            assert old in script
            script = script.replace(old, new)
        self.script = root / "farmverse-stg-pull"
        self.script.write_text(script)

    def command(self, name: str, body: str):
        path = self.bin / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def commit(self, name: str) -> str:
        path = self.origin / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "--quiet", "-m", name)
        return git(self.origin, "rev-parse", "HEAD")

    def run(self) -> int:
        return subprocess.run(["bash", str(self.script)], capture_output=True).returncode

    def read(self, name: str) -> str:
        path = self.root / name
        return path.read_text() if path.exists() else ""


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path)


def test_first_run_only_records(host):
    assert host.run() == 0
    assert host.read("deploys") == ""
    assert "監視を始めました" in host.read("slack")


def test_deploys_only_when_staging_changes(host):
    host.run()
    head = host.commit("b.txt")
    assert host.run() == 0
    assert host.run() == 0
    assert host.read("deploys") == f"stg staging {head}\n"
    assert "b.txt" in host.read("tar")
    assert "成功" in host.read("slack")
    assert "手作業" not in host.read("slack")


def test_other_branches_are_not_deployed(host):
    host.run()
    git(host.origin, "checkout", "--quiet", "-b", "develop")
    host.commit("b.txt")
    assert host.run() == 0
    assert host.read("deploys") == ""


def test_reports_files_that_need_manual_work(host):
    host.run()
    host.commit("deploy/compose.yaml")
    host.commit("deploy/host/tests/test_x.py")
    host.run()
    assert "手作業が必要" in host.read("slack")
    assert "deploy/compose.yaml" in host.read("slack")
    assert "test_x.py" not in host.read("slack")


@pytest.mark.parametrize("broken", ["deploy_fails", "down"])
def test_failure_is_reported_and_not_retried(host, broken):
    host.run()
    (host.root / broken).write_text("")
    host.commit("b.txt")
    assert host.run() == 1
    assert "失敗" in host.read("slack")
    assert "成功" not in host.read("slack")
    assert host.run() == 0
    assert len(host.read("deploys").splitlines()) == 1


def test_failure_points_to_last_successful_revision(host):
    host.run()
    good = host.commit("b.txt")
    host.run()
    (host.root / "deploy_fails").write_text("")
    bad = host.commit("c.txt")
    host.run()
    host.commit("d.txt")
    host.run()
    assert host.read("slack").count(f"deploy.sh stg {good[:10]}") == 2
    assert f"deploy.sh stg {bad[:10]}" not in host.read("slack")


def test_first_failure_names_no_revision(host):
    host.run()
    (host.root / "deploy_fails").write_text("")
    host.commit("b.txt")
    host.run()
    assert "直前に動いていた版" in host.read("slack")
    assert "deploy.sh stg" not in host.read("slack")


def test_restarting_service_is_a_failure(host):
    host.run()
    # 見るたびに NRestarts が増える
    host.command("systemctl", f'[[ "$1" == show ]] && {{ echo x >> "{host.root}/n"; wc -l < "{host.root}/n"; }}\nexit 0')
    host.commit("b.txt")
    assert host.run() == 1
    assert "失敗" in host.read("slack")


def test_interrupted_deploy_is_reported(host):
    host.run()
    (host.state / "deploying").write_text("0123456789abcdef\n")
    assert host.run() == 0
    assert "途中で止まりました" in host.read("slack")
    assert not (host.state / "deploying").exists()


def test_fetch_failure_is_reported_after_an_hour_once(host):
    host.run()
    host.origin.rename(host.root / "gone")
    assert host.run() == 1
    assert "取得できません" not in host.read("slack")
    (host.state / "fetch_failed_since").write_text("0\n")
    host.run()
    host.run()
    assert host.read("slack").count("取得できません") == 1
    (host.root / "gone").rename(host.origin)
    assert host.run() == 0
    assert "復旧" in host.read("slack")


def test_notification_is_resent(host):
    (host.root / "slack_down").write_text("")
    assert host.run() == 1
    assert host.read("slack") == ""
    (host.root / "slack_down").unlink()
    assert host.run() == 0
    assert "監視を始めました" in host.read("slack")
    assert not (host.state / "outbox").exists()
