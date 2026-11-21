#!/usr/bin/env bash
# deploy.sh から ThinkPad 上で呼ばれるデプロイ処理 (運用者ユーザーで実行。sudo はパスワードなしの範囲だけ使う)。
#
#   bash remote_deploy.sh <prod|stg> <release_dir> <revision>
set -euo pipefail

ENV_NAME="$1"
RELEASE_DIR="$2"
REVISION="$3"
SVC_USER="fv-${ENV_NAME}"
APP_DIR="/opt/farmverse/${ENV_NAME}"
ENV_FILE="/etc/farmverse/${ENV_NAME}.env"
SECRETS_FILE="/etc/farmverse/${ENV_NAME}.secrets.env"

step() { echo; echo "==> $*"; }
as_svc() { sudo -n -u "$SVC_USER" env HOME="/var/lib/${SVC_USER}" "$@"; }

for f in "$ENV_FILE" "$SECRETS_FILE" /usr/local/sbin/farmverse-ctl; do
  [[ -e "$f" ]] || { echo "${f} がありません。先に sudo bash deploy/host/bootstrap_env.sh ${ENV_NAME} を実行してください" >&2; exit 1; }
done

# 雛形に増えた項目を env ファイルに追記する (既存の値は変更しない)
example="${RELEASE_DIR}/deploy/env/${ENV_NAME}.env.example"
while IFS= read -r line; do
  key="${line%%=*}"
  if ! grep -q "^${key}=" "$ENV_FILE"; then
    printf '%s\n' "$line" >> "$ENV_FILE"
    echo "${ENV_FILE} に ${key} を追加しました"
  fi
done < <(grep -E '^[A-Z_]+=' "$example")

set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
# shellcheck source=/dev/null
. "$SECRETS_FILE"
set +a

compose() {
  docker compose --env-file "$ENV_FILE" --env-file "$SECRETS_FILE" -f "${APP_DIR}/deploy/compose.yaml" "$@"
}

# env ファイルの KEY=... を書き換える。/etc/farmverse に一時ファイルを作れないため、同じファイルに書き戻す
set_env_value() {
  local file="$1" key="$2" value="$3" content
  content="$(sed "s|^${key}=.*|${key}=${value}|" "$file")"
  printf '%s\n' "$content" > "$file"
}

step "コードを ${APP_DIR} に配置 (${REVISION})"
as_svc rsync -a --delete --exclude '.venv/' --exclude '__pycache__/' "${RELEASE_DIR}/" "${APP_DIR}/"
echo "$REVISION" | as_svc tee "${APP_DIR}/REVISION" >/dev/null

step "Python 依存関係 (uv sync --frozen)"
for app in sensor_data_reciver image_viewer switchbot_ble; do
  as_svc uv sync --quiet --frozen --no-dev --project "${APP_DIR}/server/${app}"
done

step "InfluxDB を起動"
compose up -d --wait influxdb

step "InfluxDB トークン"
influx_cli() { compose exec -T -e INFLUX_TOKEN="$INFLUX_ADMIN_TOKEN" influxdb influx "$@"; }
BUCKET_ID="$(influx_cli bucket list --org "$INFLUXDB_ORG" --name "$INFLUXDB_BUCKET" --hide-headers | awk '{print $1}')"
[[ -n "$BUCKET_ID" ]] || { echo "bucket ${INFLUXDB_BUCKET} が見つかりません" >&2; exit 1; }
if [[ -z "${INFLUXDB_TOKEN:-}" ]]; then
  INFLUXDB_TOKEN="$(influx_cli auth create --org "$INFLUXDB_ORG" --write-bucket "$BUCKET_ID" \
    --description "farmverse-${ENV_NAME} apps (write)" --json | jq -r .token)"
  set_env_value "$ENV_FILE" INFLUXDB_TOKEN "$INFLUXDB_TOKEN"
  echo "アプリ用の書き込みトークンを作成しました"
fi
if [[ -z "${GRAFANA_INFLUX_TOKEN:-}" ]]; then
  GRAFANA_INFLUX_TOKEN="$(influx_cli auth create --org "$INFLUXDB_ORG" --read-bucket "$BUCKET_ID" \
    --description "farmverse-${ENV_NAME} grafana (read)" --json | jq -r .token)"
  set_env_value "$SECRETS_FILE" GRAFANA_INFLUX_TOKEN "$GRAFANA_INFLUX_TOKEN"
  echo "Grafana 用の読み取りトークンを作成しました"
fi

step "Grafana を起動"
compose up -d --wait

step "サービスを起動 / 再起動"
sudo -n farmverse-ctl enable "$ENV_NAME"
sudo -n farmverse-ctl restart "$ENV_NAME"
# switchbot は有効化されている環境だけ再起動する (BLE アダプタを prod と共有するため、stg は既定で無効)
if systemctl is-enabled --quiet "farmverse-switchbot@${ENV_NAME}.timer" 2>/dev/null; then
  sudo -n farmverse-ctl restart "$ENV_NAME" switchbot
fi

step "状態"
compose ps --format 'table {{.Service}}\t{{.Status}}'
systemctl --no-pager --no-legend list-units "farmverse-*@${ENV_NAME}.*"
echo
echo "デプロイ完了: ${ENV_NAME} = ${REVISION}"
