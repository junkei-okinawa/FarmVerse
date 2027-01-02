"""Pi の Grafana に配る通知ルールが、Pi にあるデータだけを見ることを確かめる。"""
import re
from pathlib import Path

GRAFANA = Path(__file__).resolve().parents[3] / "server" / "grafana"
SCRIPT = GRAFANA / "scripts" / "deploy_grafana_provisioning.sh"
ALERTING = GRAFANA / "provisioning" / "alerting"


def pi_files():
    match = re.search(r"^PI_ALERTING_FILES=\(([^)]*)\)", SCRIPT.read_text(), re.M)
    assert match, "配るファイルの一覧がありません"
    return match.group(1).split()


def test_listed_files_only():
    assert sorted(pi_files()) == ["contact-points.yaml", "notification-policies.yaml", "rules.yaml"]
    assert all((ALERTING / name).is_file() for name in pi_files())


def test_no_thinkpad_only_datasource():
    for name in pi_files():
        text = (ALERTING / name).read_text()
        assert "farmverse-host-metrics" not in text, name
        assert "host_metrics" not in text, name


def test_script_copies_only_the_list():
    assert "*.yaml; do" not in SCRIPT.read_text()
