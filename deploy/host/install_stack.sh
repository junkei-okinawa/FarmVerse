#!/usr/bin/env bash
# コンテナの定義と設定 (compose・Grafana・Telegraf) を root 所有の場所に置き、起動する。
# root で動くコンテナの中身を決めるファイルなので、パスワード付きの sudo でだけ実行する。
# 初回と、これらのファイルや env の雛形を変えたときに実行する。
# レビュー済みのコミットを取り出したばかりの作業ツリーから実行すること。
#
#   sudo bash deploy/host/install_stack.sh <prod|stg>
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください: sudo bash $0 <prod|stg>" >&2
  exit 1
fi
ENV_NAME="${1:-}"
case "$ENV_NAME" in prod|stg) ;; *) echo "usage: $0 <prod|stg>" >&2; exit 2 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
STACK_DIR="/usr/local/lib/farmverse/stack/${ENV_NAME}"
ENV_FILE="/etc/farmverse/${ENV_NAME}.env"
SECRETS_FILE="/etc/farmverse/${ENV_NAME}.secrets.env"
# shellcheck source=lib.sh
. "${SCRIPT_DIR}/lib.sh"

step() { echo; echo "==> $*"; }

for f in "$ENV_FILE" "$SECRETS_FILE"; do
  [[ -f "$f" ]] || { echo "${f} がありません。先に sudo bash deploy/host/bootstrap_env.sh ${ENV_NAME} を実行してください" >&2; exit 1; }
done
append_missing_keys "$ENV_FILE" "${REPO_DIR}/deploy/env/${ENV_NAME}.env.example"
append_missing_keys "$SECRETS_FILE" "${REPO_DIR}/deploy/env/${ENV_NAME}.secrets.env.example"
if [[ "$ENV_NAME" == prod && -z "$(get_value "$SECRETS_FILE" SLACK_WEBHOOK_URL)" ]]; then
  echo "prod は SLACK_WEBHOOK_URL (${SECRETS_FILE}) の設定が必須です (アラートが通知されなくなるため)" >&2
  exit 1
fi

step "設定を ${STACK_DIR} に配置"
SOURCES=(deploy/compose.yaml deploy/telegraf server/grafana/provisioning)
for src in "${SOURCES[@]}"; do
  if [[ -n "$(find "${REPO_DIR}/${src}" -type l)" ]]; then
    echo "${src} にシンボリックリンクがあるため中止します" >&2
    exit 1
  fi
done
# 別の場所に作ってから入れ替える。途中で失敗しても、今の設定は残る
NEW_DIR="${STACK_DIR}.new"
rm -rf "$NEW_DIR"
for src in "${SOURCES[@]}"; do
  install -d -m 755 "$(dirname "${NEW_DIR}/${src}")"
  cp -R "${REPO_DIR}/${src}" "${NEW_DIR}/${src}"
done
chmod -R u=rwX,go=rX "$NEW_DIR"
if ! has_host_metrics "$ENV_FILE"; then
  # telegraf を動かさない環境でホスト監視のアラートを置くと、データがないので鳴り続ける
  rules="${NEW_DIR}/server/grafana/provisioning/alerting/host-rules.yaml"
  write_delete_rules "$rules" "$rules"
  chmod 644 "$rules"
fi
rm -rf "$STACK_DIR"
mv "$NEW_DIR" "$STACK_DIR"

compose() {
  docker compose --env-file "$ENV_FILE" --env-file "$SECRETS_FILE" -f "${STACK_DIR}/deploy/compose.yaml" "$@"
}

step "InfluxDB を起動"
compose up -d --wait influxdb

step "InfluxDB トークン"
ADMIN_TOKEN="$(get_value "$SECRETS_FILE" INFLUX_ADMIN_TOKEN)"
ORG="$(get_value "$ENV_FILE" INFLUXDB_ORG)"
BUCKET="$(get_value "$ENV_FILE" INFLUXDB_BUCKET)"
# トークンはコマンドの引数に載せず、環境変数で渡す
influx_cli() { INFLUX_TOKEN="$ADMIN_TOKEN" compose exec -T -e INFLUX_TOKEN influxdb influx "$@"; }
bucket_id() { influx_cli bucket list --org "$ORG" --name "$1" --hide-headers | awk '{print $1}'; }

BUCKET_ID="$(bucket_id "$BUCKET")" || {
  echo "InfluxDB に接続できないか、INFLUX_ADMIN_TOKEN が無効です (restore --full のあとは、移行元の operator トークンに差し替える)" >&2
  exit 1
}
[[ -n "$BUCKET_ID" ]] || { echo "bucket ${BUCKET} が見つかりません" >&2; exit 1; }
HOST_BUCKET_ID="$(bucket_id host_metrics 2>/dev/null || true)"
if [[ -z "$HOST_BUCKET_ID" ]]; then
  HOST_BUCKET_ID="$(influx_cli bucket create --org "$ORG" --name host_metrics --retention 90d --hide-headers | awk '{print $1}')"
  echo "bucket host_metrics (保持 90 日) を作成しました"
fi

# ensure_token <file> <KEY> <read|write> <bucket_id> <説明>
ensure_token() {
  local token
  [[ -z "$(get_value "$1" "$2")" ]] || return 0
  token="$(influx_cli auth create --org "$ORG" "--$3-bucket" "$4" --description "$5" --json | jq -er .token)"
  set_env_value "$1" "$2" "$token"
  echo "$2 を作成しました"
}
ensure_token "$ENV_FILE" INFLUXDB_TOKEN write "$BUCKET_ID" "farmverse-${ENV_NAME} apps (write)"
ensure_token "$SECRETS_FILE" TELEGRAF_INFLUX_TOKEN write "$HOST_BUCKET_ID" "farmverse-${ENV_NAME} telegraf (write host_metrics)"
ensure_token "$SECRETS_FILE" GRAFANA_HOST_INFLUX_TOKEN read "$HOST_BUCKET_ID" "farmverse-${ENV_NAME} grafana (read host_metrics)"
ensure_token "$SECRETS_FILE" GRAFANA_INFLUX_TOKEN read "$BUCKET_ID" "farmverse-${ENV_NAME} grafana (read)"

step "コンテナを起動"
# プロファイルを外しただけでは、起動中の telegraf は止まらない
if ! has_host_metrics "$ENV_FILE"; then
  compose --profile host-metrics rm -sf telegraf
fi
compose up -d --wait
# provisioning と telegraf.conf はマウントしたファイルなので、読み込ませるために再起動する
compose restart grafana
if has_host_metrics "$ENV_FILE"; then
  compose restart telegraf
fi
compose ps --format 'table {{.Service}}\t{{.Status}}'
echo
echo "完了しました。"
