# /// script
# requires-python = ">=3.11"
# dependencies = ["google-api-python-client>=2,<3", "google-auth>=2,<3"]
# ///
"""前月のポタ電 A の記録を集計し、当月の「月次見直し」の予定の説明欄へ追記する。

毎月 1 日に systemd タイマーから実行する。同じ月を 2 回追記しない。
  uv run monthly_report.py                      # 前月を集計して追記
  uv run monthly_report.py --month 2026-12 --dry-run   # 表示だけ
"""

import argparse
import calendar
import csv
import gzip
import json
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

CONF = Path.home() / ".config" / "farmverse"
CSV_PATH = Path.home() / "river_a_charge_log.csv"
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
TITLE = "FarmVerse 電源の月次見直し"


def read_rows(csv_path: Path, month: str) -> list[tuple[str, int | None, str]]:
    """ローテーション済み (.gz を含む) のファイルから、その月の行を時刻順に返す。"""
    rows = {}
    for path in csv_path.parent.glob(csv_path.name + "*"):
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", newline="", errors="replace") as f:
            for row in csv.reader(f):
                if len(row) >= 3 and row[0].startswith(month):
                    charge = int(row[1]) if row[1].isdigit() else None
                    rows[row[0]] = (row[0], charge, row[2])
    return [rows[key] for key in sorted(rows)]


def summarize(rows: list, log_lines: list[str], month: str) -> str:
    grid_starts, previous = 0, None
    for _, _, status in rows:
        words = status.split()
        if not words:
            continue
        if previous == "OB" and words[0] == "OL":
            grid_starts += 1
        previous = words[0]
    charges = [charge for _, charge, _ in rows if charge is not None]
    full_days = len({time[:10] for time, charge, _ in rows if charge is not None and charge >= 100})
    year, mon = map(int, month.split("-"))
    minutes = calendar.monthrange(year, mon)[1] * 24 * 60
    notices = [line for line in log_lines if "通知: " in line]
    op_fail = sum(("にできない" in n) or ("応答しない" in n) for n in notices)
    power_loss = sum("給電が止まった" in n for n in notices)
    return "\n".join(
        [
            f"【{month} の集計】",
            f"系統で充電した回数: {grid_starts}",
            f"A が100%になった日数: {full_days}",
            f"残量の最低値: {f'{min(charges)}%' if charges else '記録なし'}",
            f"プラグ操作の失敗: {op_fail} / 給電停止: {power_loss}",
            f"残量を記録できた割合: {min(100, round(100 * len(charges) / minutes))}%",
        ]
    )


def guard_log(month: str) -> list[str]:
    first = datetime.strptime(month, "%Y-%m")
    end = (first + timedelta(days=32)).replace(day=1)
    out = subprocess.run(
        ["journalctl", "_SYSTEMD_USER_UNIT=farmverse-plug-guard.service", "-o", "cat",
         "--no-pager", f"--since={first:%Y-%m-%d} 00:00:00", f"--until={end:%Y-%m-%d} 00:00:00"],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.splitlines()


def append_to_event(service, calendar_id: str, event_month: date, text: str) -> bool:
    """event_month の 2〜8 日にある見直しの予定へ追記する。追記済みなら False。"""
    start = event_month.replace(day=2)
    events = (
        service.events()
        .list(calendarId=calendar_id, singleEvents=True, q=TITLE,
              timeMin=f"{start}T00:00:00+09:00",
              timeMax=f"{start.replace(day=9)}T00:00:00+09:00")
        .execute()
        .get("items", [])
    )
    events = [e for e in events if e.get("summary") == TITLE]
    if not events:
        raise RuntimeError(f"{event_month:%Y-%m} の「{TITLE}」の予定が見つからない")
    description = events[0].get("description", "")
    if text.splitlines()[0] in description:
        return False
    service.events().patch(
        calendarId=calendar_id, eventId=events[0]["id"],
        body={"description": f"{description}\n\n{text}"},
    ).execute()
    return True


def build_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        CONF / "calendar-sa.json", scopes=SCOPES
    )
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def env_value(name: str, key: str) -> str:
    path = CONF / name
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def notify_failure(message: str) -> None:
    url = env_value("notify.env", "SLACK_WEBHOOK_URL")
    if not url:
        return
    request = urllib.request.Request(
        url, data=json.dumps({"text": message}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except OSError as error:
        print(f"Slack へ送れない: {type(error).__name__}", file=sys.stderr)


def main() -> None:
    today = date.today()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", default=f"{today.replace(day=1) - timedelta(days=1):%Y-%m}")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        rows = read_rows(CSV_PATH, args.month)
        text = summarize(rows, guard_log(args.month), args.month)
        print(text)
        if args.dry_run:
            return
        # 追記先は、集計した月の翌月の予定
        event_month = (datetime.strptime(args.month, "%Y-%m").date() + timedelta(days=32)).replace(day=1)
        added = append_to_event(
            build_service(), env_value("calendar.env", "CALENDAR_ID"), event_month, text
        )
        print("予定に追記した" if added else "追記済みのため何もしない")
    except Exception as error:
        notify_failure(f"[FarmVerse 電源] {args.month} の月次集計に失敗: {type(error).__name__}")
        raise


if __name__ == "__main__":
    main()
