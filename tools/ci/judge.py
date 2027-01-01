"""必須チェック (required) の判定。どのテストを動かすかと、結果が合格かを決める。

select <base> <head>: 変更のあるテストを GITHUB_OUTPUT に書く
verify: NEEDS (ワークフローの toJSON(needs)) を読み、不合格なら終了コード 1
"""

import json
import os
import subprocess
import sys

# テストの名前 → そのテストが読むパスの先頭。テストが別の場所を読むようになったら足す
SUITES = {
    "sensor_data_reciver": ("server/sensor_data_reciver/",),
    "switchbot_ble": ("server/switchbot_ble/",),
    "deploy": ("deploy/", "server/grafana/"),
    "pr_review": ("tools/pr-review/",),
    "xiao_s3_sense": ("devices/xiao_esp32s3_sense/",),
    "usb_cdc_receiver": ("server/usb_cdc_receiver/",),
    "m5stack_frame": ("devices/m5stack_unit_cam/",),
    "espnow_sender": ("devices/espnow_test_sender/",),
    "ina226_core": ("devices/ina226_power_monitor/",),
    "xiao_c6_temp": ("devices/xiao_esp32c6_temp_sensor/",),
    "xiao_s3_temp": ("devices/xiao_esp32s3_temp_sensor/",),
}
# 判定の仕組みが変わったら、全部動かす
ALL = ("tools/ci/", ".github/workflows/required.yml")


def select(paths):
    everything = any(p.startswith(ALL) for p in paths)
    return {name: everything or any(p.startswith(prefixes) for p in paths)
            for name, prefixes in SUITES.items()}


def changed_paths(base, head):
    # --no-renames: 移動は、移動元と移動先の両方を変更とみなす
    out = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"],
                         check=True, capture_output=True).stdout
    return [p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p]


def failures(needs):
    """選ばれたテストは success、選ばれなかったテストは skipped だけを合格にする。"""
    chosen = needs.get("select", {})
    if chosen.get("result") != "success":
        return ["select が成功していません"]
    bad = []
    for name in SUITES:
        flag = chosen.get("outputs", {}).get(name)
        result = needs.get(name, {}).get("result")
        expected = {"true": "success", "false": "skipped"}.get(flag)
        if expected is None or result != expected:
            bad.append(f"{name}: 選択={flag} 結果={result}")
    return bad


def main(argv):
    if len(argv) == 3 and argv[0] == "select":
        lines = [f"{k}={str(v).lower()}" for k, v in select(changed_paths(argv[1], argv[2])).items()]
        print("\n".join(lines))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return 0
    if argv == ["verify"]:
        bad = failures(json.loads(os.environ["NEEDS"]))
        print("\n".join(bad) or "合格")
        return 1 if bad else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
