import importlib.util
import re
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
# conftest なしで読めるように、パスを指定して読み込む
spec = importlib.util.spec_from_file_location("ci_judge", HERE / "judge.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


def chosen(*paths):
    return {k for k, v in ci.select(paths).items() if v}


def test_only_changed_parts():
    assert chosen("docs/SECURITY.md") == set()
    assert chosen("server/switchbot_ble/main.py") == {"switchbot_ble"}
    assert chosen("server/grafana/provisioning/alerting/host-rules.yaml") == {"deploy"}


@pytest.mark.parametrize("path", ["tools/ci/judge.py", ".github/workflows/required.yml"])
def test_judge_changes_run_everything(path):
    assert chosen(path) == set(ci.SUITES)


def needs(selected=(), **results):
    out = {"select": {"result": "success", "outputs": {n: str(n in selected).lower() for n in ci.SUITES}}}
    for name in ci.SUITES:
        out[name] = {"result": results.get(name, "success" if name in selected else "skipped")}
    return out


def test_verify_passes_only_expected_results():
    assert ci.failures(needs()) == []
    assert ci.failures(needs(["deploy"])) == []
    for result in ("failure", "cancelled", "skipped"):
        assert ci.failures(needs(["deploy"], deploy=result))


def test_verify_fails_closed():
    broken = needs()
    broken["select"]["result"] = "failure"
    assert ci.failures(broken)
    missing = needs()
    del missing["select"]["outputs"]["deploy"]
    assert ci.failures(missing)
    assert ci.failures({})


def test_workflow_copy_is_identical():
    applied = ROOT / ".github/workflows/required.yml"
    if not applied.exists():
        pytest.skip("ワークフローは junkei が反映する")
    assert applied.read_bytes() == (HERE / "required.yml").read_bytes()


@pytest.mark.parametrize("path", [HERE / "required.yml", ROOT / ".github/workflows/required.yml"])
def test_workflow_matches_suites(path):
    """ジョブ・needs・outputs・if が SUITES と対応していること。"""
    if not path.exists():
        pytest.skip("ワークフローは junkei が反映する")
    text = path.read_text(encoding="utf-8")
    jobs = set(re.findall(r"^  (\w+):$", text.split("\njobs:\n")[1], re.M))
    assert jobs == set(ci.SUITES) | {"select", "required"}
    for name in ci.SUITES:
        assert f"      {name}: ${{{{ steps.select.outputs.{name} }}}}\n" in text
        assert f"  {name}:\n    needs: select\n    if: needs.select.outputs.{name} == 'true'\n" in text
    listed = re.search(r"^    needs: \[(.+)\]$", text, re.M).group(1).split(", ")
    assert set(listed) == set(ci.SUITES) | {"select"}
    # always() がないと、省略されたテストがあるだけで required ごと省略され、判定が動かない
    required = text.split("\n  required:\n")[1]
    for line in ("    if: always()\n", "          NEEDS: ${{ toJSON(needs) }}\n",
                 "        run: python3 tools/ci/judge.py verify\n"):
        assert line in required
