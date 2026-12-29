#!/usr/bin/env bash
# FarmVerse を ThinkPad の prod / stg 環境にデプロイする (Mac などの開発ホストで実行)。
# 設計: docs/2_ServerMigration/04_開発環境とリモートアクセス設計.md 1 章
#
#   deploy/deploy.sh stg [ref]     # ref の既定は HEAD。検証中のブランチやコミットを載せる
#   deploy/deploy.sh prod <tag>    # prod はタグだけを受け付ける
#
# git archive でコミット済みの内容だけを転送するため、作業ツリーの未コミットの変更は含まれない。
#
# 環境変数:
#   FV_HOST  接続先 (既定: farmverse-srv.local)
#   FV_SSH   ssh オプション (既定: -i ~/.ssh/thinkpad001_id_rsa -o IdentitiesOnly=yes)
set -euo pipefail

ENV_NAME="${1:-}"
REF="${2:-HEAD}"
case "$ENV_NAME" in prod|stg) ;; *) echo "usage: $0 <prod|stg> [ref]" >&2; exit 2 ;; esac

FV_HOST="${FV_HOST:-farmverse-srv.local}"
read -r -a SSH_OPTS <<< "${FV_SSH:--i $HOME/.ssh/thinkpad001_id_rsa -o IdentitiesOnly=yes}"
REPO_ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"

SHA="$(git -C "$REPO_ROOT" rev-parse --verify "${REF}^{commit}")"
if [[ "$ENV_NAME" == prod ]] && ! git -C "$REPO_ROOT" describe --exact-match --tags "$SHA" >/dev/null 2>&1; then
  echo "prod にはタグの付いたコミットだけをデプロイできます (ref=${REF})" >&2
  exit 1
fi
DESCRIBE="$(git -C "$REPO_ROOT" describe --always --tags "$SHA")"

echo "==> ${ENV_NAME} に ${DESCRIBE} (${SHA:0:10}) をデプロイします (host: ${FV_HOST})"
# 展開と反映は、ThinkPad に root 所有で置いた farmverse-deploy が行う。
# compose・Grafana・Telegraf の設定は反映されない (ThinkPad で install_stack.sh を実行する)
git -C "$REPO_ROOT" archive --format=tar "$SHA" \
  | ssh "${SSH_OPTS[@]}" "$FV_HOST" "sudo -n /usr/local/sbin/farmverse-deploy '${ENV_NAME}' '${DESCRIBE} ${SHA}'"
