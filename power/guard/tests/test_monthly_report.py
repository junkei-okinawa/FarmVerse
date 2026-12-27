import gzip
import importlib.util
from datetime import date
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "monthly_report", Path(__file__).resolve().parents[1] / "monthly_report.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class FakeCalendar:
    def __init__(self, items):
        self.items, self.patches = items, []

    def events(self):
        return self

    def list(self, **kwargs):
        self._result = {"items": self.items}
        return self

    def patch(self, **kwargs):
        self.patches.append(kwargs)
        self.items[0]["description"] = kwargs["body"]["description"]
        self._result = {}
        return self

    def execute(self):
        return self._result


def test_reads_rotated_files_and_counts(tmp_path):
    path = tmp_path / "log.csv"
    with gzip.open(tmp_path / "log.csv-20270115.gz", "wt") as f:
        f.write("time,charge,status\n2027-01-01 00:00:00,25,OB DISCHRG\n2027-01-01 00:01:00,26,OL CHRG\n")
    path.write_text(
        "time,charge,status\n2027-01-20 12:00:00,100,OB\n2027-01-20 12:01:00,,\n"
        "2027-01-21 00:00:00,24,OB\n2027-01-21 00:01:00,27,OL CHRG\n2027-02-01 00:00:00,9,OB\n"
    )
    lines = [
        "2027-01-05 通知: プラグ 1 が 300 秒応答しない",
        "2027-01-05 通知: ThinkPad への給電が止まった",
        "2027-01-05 通知: プラグ 1 の応答が戻った",
    ]
    text = report.summarize(report.read_rows(path, "2027-01"), lines, "2027-01")
    assert "系統で充電した回数: 2" in text
    assert "A が100%になった日数: 1" in text
    assert "残量の最低値: 24%" in text
    assert "プラグ操作の失敗: 1 / 給電停止: 1" in text


def test_appends_only_once():
    fake = FakeCalendar([{"id": "1", "summary": report.TITLE, "description": "元の説明"}])
    text = "【2027-01 の集計】\n系統で充電した回数: 2"
    assert report.append_to_event(fake, "cal", date(2027, 2, 1), text)
    assert not report.append_to_event(fake, "cal", date(2027, 2, 1), text)
    assert len(fake.patches) == 1
    assert fake.items[0]["description"].startswith("元の説明\n\n【2027-01")


def test_missing_event_is_an_error():
    with pytest.raises(RuntimeError):
        report.append_to_event(FakeCalendar([]), "cal", date(2027, 2, 1), "x")
