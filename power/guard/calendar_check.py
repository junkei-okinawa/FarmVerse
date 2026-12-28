# /// script
# requires-python = ">=3.11"
# dependencies = ["google-api-python-client>=2,<3", "google-auth>=2,<3"]
# ///
"""サービスアカウントが専用カレンダーの予定を読めることを確かめる (書き込みはしない)。

使い方: uv run calendar_check.py
"""

from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build

CONF = Path.home() / ".config" / "farmverse"
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


def main() -> None:
    env = dict(
        line.split("=", 1) for line in (CONF / "calendar.env").read_text().splitlines() if "=" in line
    )
    creds = service_account.Credentials.from_service_account_file(
        CONF / "calendar-sa.json", scopes=SCOPES
    )
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    result = (
        service.events()
        .list(calendarId=env["CALENDAR_ID"], singleEvents=True, orderBy="startTime",
              timeMin="2027-01-01T00:00:00+09:00", maxResults=3)
        .execute()
    )
    print(f"アクセス権: {result.get('accessRole')} (writer なら追記できる)")
    for event in result.get("items", []):
        print(event["start"].get("dateTime"), event.get("summary"))


if __name__ == "__main__":
    main()
