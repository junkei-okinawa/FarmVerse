"""偽の upsc / kasa / ip / ping / curl を PATH に置いて、見張りを数周だけ回す。"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "farmverse-plug-guard"
MAC = "ec:b9:31:ff:b7:2a"
NEW_IP = "192.168.0.8"

FAKES = {
    # timeout は macOS に無いので、時間制限なしで実行する
    "timeout": 'shift; exec "$@"',
    "upsc": 'cat "$FAKE/charge" 2>/dev/null',
    # ARP 表は ping (走査) のあとにだけプラグが載る
    "ping": 'touch "$FAKE/swept"',
    "ip": f'[ -e "$FAKE/swept" ] && [ -e "$FAKE/plug_on_lan" ] && echo "{NEW_IP} dev w lladdr {MAC} STALE"; true',
    "kasa": f"""
if [ "$2" != "{NEW_IP}" ] || [ ! -e "$FAKE/plug_on_lan" ]; then
  echo "Raised error: Timed out getting discovery response for $2"; exit 1
fi
case "$3" in
  state) echo "Device state: $(cat "$FAKE/state")"; echo "MAC (rssi): {MAC.upper()} (-60)" ;;
  on)  echo "on" >> "$FAKE/cmds"; [ -e "$FAKE/stuck" ] || echo True > "$FAKE/state" ;;
  off) echo "off" >> "$FAKE/cmds"; [ -e "$FAKE/stuck" ] || echo False > "$FAKE/state" ;;
esac
""",
    "curl": 'cat >/dev/null; [ -e "$FAKE/offline" ] && exit 7; printf "%s\\n" "$@" >> "$FAKE/slack"',
}


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    fake = tmp_path / "fake"
    conf = tmp_path / "conf"
    for d in (bin_dir, fake, conf, tmp_path / "state"):
        d.mkdir()
    for name, body in FAKES.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    (conf / "tapo.env").write_text("TAPO_EMAIL=a@example.com\nTAPO_PASSWORD=x\n")
    (conf / "notify.env").write_text("SLACK_WEBHOOK_URL=https://example.invalid/hook\n")
    (fake / "charge").write_text("28\n")
    (fake / "state").write_text("False\n")
    (fake / "plug_on_lan").touch()
    (tmp_path / "ac").write_text("1\n")
    (tmp_path / "state" / "plug_ip").write_text("192.168.0.25\n")  # 古い IP
    return tmp_path


def run(tmp, cycles=1, **extra):
    environ = {
        **os.environ,
        "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}",
        "FAKE": str(tmp / "fake"),
        "CONF_DIR": str(tmp / "conf"),
        "STATE_DIR": str(tmp / "state"),
        "KASA_BIN": str(tmp / "bin" / "kasa"),
        "AC_FILE": str(tmp / "ac"),
        "INTERVAL": "0",
        "MAX_CYCLES": str(cycles),
        **extra,
    }
    return subprocess.run(
        [shutil.which("bash"), str(SCRIPT)],
        env=environ, capture_output=True, text=True, timeout=120, check=True,
    ).stdout


def read(tmp, name):
    path = tmp / "fake" / name
    return path.read_text() if path.exists() else ""


def test_finds_plug_after_ip_change(env):
    (env / "fake" / "charge").write_text("25\n")
    out = run(env)
    assert f"192.168.0.25 -> {NEW_IP}" in out
    assert read(env, "cmds") == "on\n"
    assert read(env, "state") == "True\n"
    assert (env / "state" / "plug_ip").read_text() == f"{NEW_IP}\n"


def test_turns_off_at_upper_threshold(env):
    (env / "fake" / "charge").write_text("40\n")
    (env / "fake" / "state").write_text("True\n")
    run(env)
    assert read(env, "cmds") == "off\n"


def test_does_nothing_between_thresholds(env):
    run(env, cycles=3)
    assert read(env, "cmds") == ""
    assert read(env, "slack") == ""


def test_unreachable_plug_is_reported_while_charge_is_still_high(env):
    (env / "fake" / "plug_on_lan").unlink()
    run(env, cycles=2, ALERT_AFTER="0")
    assert "応答しない" in read(env, "slack")
    assert read(env, "slack").count("応答しない") == 1


def test_command_without_effect_is_a_failure(env):
    (env / "fake" / "charge").write_text("24\n")
    (env / "fake" / "stuck").touch()
    out = run(env, cycles=2)
    assert "にできなかった" in out
    assert "手動で確認" in read(env, "slack")


def test_notification_is_resent_after_network_returns(env):
    (env / "ac").write_text("0\n")
    (env / "fake" / "offline").touch()
    run(env, cycles=2)
    assert read(env, "slack") == ""
    (env / "fake" / "offline").unlink()
    run(env)
    assert "給電が止まった" in read(env, "slack")


def test_low_charge_is_reported(env):
    (env / "fake" / "charge").write_text("20\n")
    run(env)
    assert "20%" in read(env, "slack")


def test_unreadable_ups_turns_plug_on(env):
    (env / "fake" / "charge").unlink()
    run(env, FAIL_LIMIT="0")
    assert read(env, "cmds") == "on\n"
