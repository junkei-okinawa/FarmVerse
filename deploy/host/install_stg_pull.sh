#!/usr/bin/env bash
# staging の stg への自動デプロイ (farmverse-stg-pull) を ThinkPad に入れる。
# root で動くスクリプトを置くので、レビュー済みのコミットを取り出したばかりの作業ツリーから実行すること。
# 先に stg の初期構築 (bootstrap_env.sh stg と install_stack.sh stg) を済ませておく。
#
#   sudo bash deploy/host/install_stg_pull.sh
#
# 何度実行しても同じ結果になる。止めるとき: sudo systemctl disable --now farmverse-stg-pull.timer
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください: sudo bash $0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="/etc/farmverse/stg-pull.env"
# shellcheck source=lib.sh
. "${SCRIPT_DIR}/lib.sh"

for cmd in git curl jq timeout /usr/local/sbin/farmverse-deploy; do
  command -v "$cmd" >/dev/null || { echo "${cmd} がありません" >&2; exit 1; }
done

if ! id fv-fetch >/dev/null 2>&1; then
  useradd --system --create-home --home-dir /var/lib/fv-fetch --shell /usr/sbin/nologin fv-fetch
fi
chmod 700 /var/lib/fv-fetch
install -d -m 700 /var/lib/farmverse-stg-pull
install -d -m 755 /usr/local/lib/farmverse
install -m 644 "${SCRIPT_DIR}/lib.sh" /usr/local/lib/farmverse/
install -m 755 "${SCRIPT_DIR}/farmverse-stg-pull" /usr/local/sbin/farmverse-stg-pull
install -m 644 "${SCRIPT_DIR}/../systemd/"farmverse-stg-pull.{service,timer} /etc/systemd/system/
systemctl daemon-reload

if [[ ! -f "$ENV_FILE" ]]; then
  install -m 600 "${SCRIPT_DIR}/../env/stg-pull.env.example" "$ENV_FILE"
fi
chown root:root "$ENV_FILE"
chmod 600 "$ENV_FILE"
if [[ ! "$(get_value "$ENV_FILE" SLACK_WEBHOOK_URL)" =~ ^https://hooks\.slack\.com/[A-Za-z0-9/_-]+$ ]]; then
  echo "通知先がないか形が違うので、まだ有効にしていません。sudoedit ${ENV_FILE} で SLACK_WEBHOOK_URL を入れて、もう一度実行してください"
  exit 1
fi
systemctl enable --now farmverse-stg-pull.timer
echo "有効にしました。数分以内に Slack に「監視を始めました」が届くことを確かめてください"
