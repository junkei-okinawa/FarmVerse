#!/usr/bin/env bash
# ThinkPad の Wi-Fi 接続に固定 IP を「追加」する (DHCP はそのまま残す)。
# ルーターで DHCP の固定割り当てができないため、端末側で固定する。
# DHCP のアドレスも併用するので、固定 IP の設定を誤っても SSH で締め出されない。
#
#   sudo bash deploy/host/set_static_ip.sh <固定IP> [接続名]
#   例: sudo bash deploy/host/set_static_ip.sh 192.168.0.200
#
# 固定 IP はルーターの DHCP 割り当て範囲の外から選ぶこと (範囲内だと他の端末と衝突する恐れがある)。
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください" >&2
  exit 1
fi

STATIC_IP="${1:-}"
CON="${2:-$(nmcli -g GENERAL.CONNECTION device show wlp1s0)}"
[[ "$STATIC_IP" =~ ^192\.168\.0\.([0-9]{1,3})$ ]] || { echo "usage: $0 192.168.0.N [接続名]" >&2; exit 2; }

if ping -c 2 -W 1 "$STATIC_IP" >/dev/null 2>&1 && ! ip -4 addr show | grep -q "inet ${STATIC_IP}/"; then
  echo "${STATIC_IP} は他の端末が使用中です。別のアドレスを選んでください" >&2
  exit 1
fi

echo "==> ${CON}: DHCP (ipv4.method=auto) を維持したまま ${STATIC_IP}/24 を追加"
nmcli connection modify "$CON" ipv4.method auto ipv4.addresses "${STATIC_IP}/24"
nmcli device reapply wlp1s0

sleep 3
ip -4 -br addr show wlp1s0
echo
echo "Mac 側の /etc/hosts に次の 1 行を追加してください:"
echo "  ${STATIC_IP} farmverse-srv farmverse-srv.local"
