# shellcheck shell=bash
# farmverse-backup と farmverse-restore-test が共通で使う関数 (/usr/local/lib/farmverse/backup-lib.sh)。
# 読み込む前に、ENV_NAME を設定する。

ENV_FILE="/etc/farmverse/${ENV_NAME}.env"
SECRETS_FILE="/etc/farmverse/${ENV_NAME}.secrets.env"
COMPOSE_FILE_PATH="/usr/local/lib/farmverse/stack/${ENV_NAME}/deploy/compose.yaml"

die() { echo "$*" >&2; exit 1; }

compose() {
  docker compose --env-file "$ENV_FILE" --env-file "$SECRETS_FILE" -f "$COMPOSE_FILE_PATH" "$@"
}

# バックアップと復元には operator トークンが要る。初期構築した環境では INFLUX_ADMIN_TOKEN がそれに当たる。
# トークンはコマンドの引数に載せず、環境変数で渡す
influx_cli() {
  INFLUX_TOKEN="$(get_value "$SECRETS_FILE" INFLUX_ADMIN_TOKEN)" compose exec -T -e INFLUX_TOKEN influxdb influx "$@"
}

# flux_value <列の名前> <query>: 結果の 1 行目の、その列の値を出す
flux_value() {
  local column="$1" query="$2" out
  out="$(influx_cli query --org "$ORG" --raw "$query")" || return 1
  printf '%s\n' "$out" | tr -d '\r' | awk -F, -v col="$column" '
    /^#/ || NF < 2 { next }
    !found { for (i = 1; i <= NF; i++) if ($i == col) { found = i }; next }
    { print $found; exit }'
}

# bucket_stats <bucket> <stop>: 「件数 最新の時刻」を出す (stop より前のデータ)
bucket_stats() {
  local range="from(bucket: \"$1\") |> range(start: 1970-01-01T00:00:00Z, stop: $2)" count last
  count="$(flux_value _value "$range |> count() |> group() |> sum()")" || return 1
  last="$(flux_value _time "$range |> last() |> keep(columns: [\"_time\"]) |> group() |> max(column: \"_time\")")" || return 1
  echo "${count:-0} ${last:-none}"
}

MARGIN_KB=$((2 * 1024 * 1024)) # 取ったあと・戻したあとにも残す空き
# 使用中のディレクトリは、数える間にファイルが消えて du が失敗することがある。合計は出るので使う
size_kb() { { du -sk "$1" 2>/dev/null || true; } | awk '{print $1}'; }
free_kb() { df -Pk "$1" | awk 'NR == 2 {print $4}'; }

# prod と stg は同じディスクを使う。空き容量の確認が互いの使用分を見落とさないように、1 つずつ実行する
lock_disk() {
  local dir="/var/backups/farmverse"
  mkdir -p "$dir"
  exec 8>"${dir}/.lock"
  flock -w 3600 8 || die "別のバックアップか復元の試験が 1 時間以上終わりません"
}
