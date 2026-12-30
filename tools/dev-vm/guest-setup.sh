#!/usr/bin/env bash
# VM の中の準備 (root で実行)。deploy/host/setup_host.sh のうち、
# stg のコンテナと systemd ユニットを動かすのに要る分だけを行う。
# 実機向けの設定 (TLP、ufw、SSH、udev、UPower など) は行わない。
set -euo pipefail

[[ "$(systemd-detect-virt)" != none ]] || { echo "VM の中でだけ実行してください" >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-compose-v2 jq curl rsync openssl gpg

install -d -m 755 /opt/farmverse /srv/farmverse /etc/farmverse
id fv-stg >/dev/null 2>&1 \
  || useradd --system --create-home --home-dir /var/lib/fv-stg --shell /usr/sbin/nologin fv-stg
usermod -aG dialout fv-stg
install -d -m 755 -o fv-stg -g fv-stg /opt/farmverse/stg
install -d -m 750 -o fv-stg -g fv-stg /srv/farmverse/stg
