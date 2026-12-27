#!/usr/bin/env bash
# 初回だけ: Google Cloud のプロジェクト、サービスアカウント、鍵を作る。
# sudo は付けない。先に `gcloud auth login --no-launch-browser` を済ませる。
#   使い方: bash calendar-setup.sh <カレンダー ID> [プロジェクト ID]
# 途中で失敗したら、表示されたプロジェクト ID を第 2 引数に付けて再実行する。
set -euo pipefail

CALENDAR_ID="${1:?使い方: bash calendar-setup.sh <カレンダー ID> [プロジェクト ID]}"
PROJECT_ID="${2:-farmverse-cal-$(date +%y%m%d)-$((RANDOM % 9000 + 1000))}"
CONF="$HOME/.config/farmverse"
KEY="$CONF/calendar-sa.json"
SA="farmverse-calendar@${PROJECT_ID}.iam.gserviceaccount.com"

[ "$(id -u)" != 0 ] || { echo "sudo を付けずに実行してください" >&2; exit 1; }
umask 077
mkdir -p "$CONF"

echo "プロジェクト ID: $PROJECT_ID"
gcloud projects describe "$PROJECT_ID" >/dev/null 2>&1 ||
  gcloud projects create "$PROJECT_ID" --name="FarmVerse"
gcloud services enable calendar-json.googleapis.com --project="$PROJECT_ID"
gcloud iam service-accounts describe "$SA" --project="$PROJECT_ID" >/dev/null 2>&1 ||
  gcloud iam service-accounts create farmverse-calendar \
    --display-name="FarmVerse calendar" --project="$PROJECT_ID"

if [ ! -s "$KEY" ]; then
  # 作った直後のサービスアカウントは、反映まで少し時間がかかる
  for i in 1 2 3 4 5 6; do
    gcloud iam service-accounts keys create "$KEY" --iam-account="$SA" --project="$PROJECT_ID" && break
    [ "$i" = 6 ] && exit 1
    sleep 10
  done
fi
chmod 600 "$KEY"
echo "CALENDAR_ID=$CALENDAR_ID" > "$CONF/calendar.env"

echo
echo "完了。カレンダーを次のアドレスに「予定の変更」権限で共有してください:"
echo "  $SA"
