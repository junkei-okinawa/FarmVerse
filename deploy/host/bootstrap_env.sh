#!/usr/bin/env bash
# FarmVerse の環境 (prod / stg) を ThinkPad 上に初期構築する。環境ごとに 1 回だけ sudo で実行する。
# 設計: docs/2_ServerMigration/02_サーバー構築設計.md 2 章, 03_アプリ移行設計.md 2.2 節
#
#   sudo bash deploy/host/bootstrap_env.sh <prod|stg>
#
# 何度実行しても既存の秘密情報や TLS 証明書は上書きしない (冪等)。
# systemd ユニットを変更した場合も、このスクリプトを再実行して反映する。
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください: sudo bash $0 <prod|stg>" >&2
  exit 1
fi

ENV_NAME="${1:-}"
case "$ENV_NAME" in prod|stg) ;; *) echo "usage: $0 <prod|stg>" >&2; exit 2 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
OPERATOR="${SUDO_USER:-junkei}"
SVC_USER="fv-${ENV_NAME}"
SRV_DIR="/srv/farmverse/${ENV_NAME}"
ENV_FILE="/etc/farmverse/${ENV_NAME}.env"
SECRETS_FILE="/etc/farmverse/${ENV_NAME}.secrets.env"

step() { echo; echo "==> $*"; }
rand() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }

id "$SVC_USER" >/dev/null 2>&1 || { echo "${SVC_USER} がありません。先に setup_host.sh を実行してください" >&2; exit 1; }

step "データディレクトリ (${SRV_DIR})"
# この中は fv-<env> (デプロイしたコード) が書き換えられる。リンクを root がたどらないようにする
for d in images tls; do
  if [[ -L "$SRV_DIR/$d" ]]; then
    echo "$SRV_DIR/$d がシンボリックリンクです。中身を確かめてから消してください" >&2
    exit 1
  fi
done
install -d -m 750 -o "$SVC_USER" -g "$SVC_USER" "$SRV_DIR" "$SRV_DIR/images" "$SRV_DIR/tls"
# 以前の版が作った backups/ は UID 1000 (運用者) と fv-<env> が読めた。root だけにする
if [[ -d "$SRV_DIR/backups" && ! -L "$SRV_DIR/backups" ]]; then
  chown root:root "$SRV_DIR/backups"
  chmod 700 "$SRV_DIR/backups"
fi

step "image_viewer 用の自己署名 TLS 証明書"
# root ではなく fv-<env> として作る
as_svc() { runuser -u "$SVC_USER" -- "$@"; }
if ! as_svc test -f "$SRV_DIR/tls/cert.pem"; then
  as_svc openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
    -keyout "$SRV_DIR/tls/key.pem" -out "$SRV_DIR/tls/cert.pem" \
    -subj "/CN=farmverse-srv" \
    -addext "subjectAltName=DNS:farmverse-srv,DNS:farmverse-srv.local" 2>/dev/null
  as_svc chmod 600 "$SRV_DIR/tls/key.pem"
  as_svc chmod 644 "$SRV_DIR/tls/cert.pem"
else
  echo "既存の証明書を使います"
fi

step "env ファイル (${ENV_FILE}, ${SECRETS_FILE})"
if [[ ! -f "$ENV_FILE" ]]; then
  install -m 640 -o root -g "$SVC_USER" "${DEPLOY_DIR}/env/${ENV_NAME}.env.example" "$ENV_FILE"
else
  echo "既存の ${ENV_FILE} を使います"
fi
if [[ ! -f "$SECRETS_FILE" ]]; then
  sed -e "s|^INFLUX_ADMIN_PASSWORD=.*|INFLUX_ADMIN_PASSWORD=$(rand 32)|" \
      -e "s|^INFLUX_ADMIN_TOKEN=.*|INFLUX_ADMIN_TOKEN=$(rand 64)|" \
      -e "s|^GRAFANA_ADMIN_PASSWORD=.*|GRAFANA_ADMIN_PASSWORD=$(rand 24)|" \
      "${DEPLOY_DIR}/env/${ENV_NAME}.secrets.env.example" | install -m 600 /dev/stdin "$SECRETS_FILE"
else
  echo "既存の ${SECRETS_FILE} を使います"
fi
# env は root が読んで docker compose に渡すので、運用者が書き換えられない所有者にする (既存のファイルにも適用する)
chown "root:$SVC_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"
chown root:root "$SECRETS_FILE"
chmod 600 "$SECRETS_FILE"

step "systemd ユニット"
install -m 644 "${DEPLOY_DIR}/systemd/"farmverse-*@.{service,timer} /etc/systemd/system/
# インスタンス固有の drop-in (例: farmverse-switchbot@stg.timer.d)
for dropin in "${DEPLOY_DIR}/systemd/"*.d; do
  [[ -d "$dropin" ]] || continue
  install -d "/etc/systemd/system/$(basename "$dropin")"
  install -m 644 "$dropin"/*.conf "/etc/systemd/system/$(basename "$dropin")/"
done
# ホスト共通: BlueZ を毎晩 3:00 に再起動して BLE スキャンの詰まりを防ぐ
install -m 644 "${SCRIPT_DIR}/files/etc/systemd/system/"nightly-bluetooth-restart.{service,timer} /etc/systemd/system/
# ホスト共通: 内蔵 BT の xHCI コントローラーが落ちたときの自動復旧 (switchbot の OnFailure から起動)
install -m 755 "${SCRIPT_DIR}/farmverse-bt-recover" /usr/local/sbin/farmverse-bt-recover
install -m 644 "${SCRIPT_DIR}/files/etc/systemd/system/farmverse-bt-recover.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nightly-bluetooth-restart.timer

step "バックアップ"
install -d -m 755 /usr/local/lib/farmverse
install -m 644 "${SCRIPT_DIR}/lib.sh" "${SCRIPT_DIR}/backup-lib.sh" /usr/local/lib/farmverse/
install -m 755 "${SCRIPT_DIR}/farmverse-backup" "${SCRIPT_DIR}/farmverse-restore-test" /usr/local/sbin/
if [[ -s /etc/farmverse/backup-pubkey.asc ]]; then
  systemctl enable --now "farmverse-backup@${ENV_NAME}.timer"
else
  echo "/etc/farmverse/backup-pubkey.asc がないので、バックアップは有効にしていません (05_バックアップと復元.md)"
fi

step "運用コマンド (farmverse-ctl) と sudoers"
install -m 755 "${SCRIPT_DIR}/farmverse-ctl" /usr/local/sbin/farmverse-ctl
install -m 755 "${SCRIPT_DIR}/farmverse-deploy" /usr/local/sbin/farmverse-deploy
SUDOERS_TMP="$(mktemp)"
cat > "$SUDOERS_TMP" <<EOF
# FarmVerse: deploy.sh がパスワードなしで実行できる操作 (bootstrap_env.sh が生成)
${OPERATOR} ALL=(root) NOPASSWD: /usr/local/sbin/farmverse-ctl, /usr/local/sbin/farmverse-deploy
EOF
visudo -cf "$SUDOERS_TMP" >/dev/null
install -m 440 "$SUDOERS_TMP" /etc/sudoers.d/farmverse
rm -f "$SUDOERS_TMP"

echo
echo "完了しました。続けて sudo bash deploy/host/install_stack.sh ${ENV_NAME} を実行し、"
echo "そのあと開発ホストから deploy/deploy.sh ${ENV_NAME} でアプリをデプロイしてください。"
