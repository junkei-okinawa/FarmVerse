#!/usr/bin/env bash
# EcoFlow River 3 Plus (ポタ電) の監視をセットアップする。
# 設計: docs/2_ServerMigration/02_サーバー構築設計.md「ポタ電 (River 3 Plus) の監視」
#
# 前提: sudo apt install nut 済み、River 3 Plus の USB-B ポートと ThinkPad の USB-A をケーブルで接続済み
# 使い方 (ThinkPad 上で): sudo bash deploy/host/setup_power_station.sh
# 何度実行しても同じ結果になる (冪等)。再起動は不要。
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください: sudo bash $0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
FILES_DIR="${SCRIPT_DIR}/files"

step() { echo; echo "==> $*"; }

if ! command -v upsd >/dev/null && [[ ! -x /usr/sbin/upsd ]]; then
  echo "NUT が入っていません: sudo apt install nut" >&2
  exit 1
fi

step "USB の固定名と自動サスペンドの除外 (udev / TLP)"
install -m 644 "${DEPLOY_DIR}/udev/71-farmverse-river3.rules" /etc/udev/rules.d/
install -m 644 "${FILES_DIR}/etc/tlp.d/50-farmverse.conf" /etc/tlp.d/
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=3746
udevadm trigger --action=add --subsystem-match=tty
udevadm settle
tlp start >/dev/null

step "NUT (残量・AC 状態の監視のみ。自動シャットダウンはしない)"
for f in nut.conf ups.conf upsd.conf; do
  install -m 640 -o root -g nut "${FILES_DIR}/etc/nut/${f}" "/etc/nut/${f}"
done
# 監視だけなので upsmon は使わない (nut.conf のコメント参照)
systemctl disable --now nut-monitor.service 2>/dev/null || true
systemctl mask nut-monitor.service
systemctl reset-failed 'nut-*' 2>/dev/null || true
# ups.conf からドライバーのユニット (nut-driver@river3) を作り直す
if command -v nut-driver-enumerator.sh >/dev/null; then
  nut-driver-enumerator.sh --reconfigure >/dev/null || true
elif [[ -x /usr/libexec/nut-driver-enumerator.sh ]]; then
  /usr/libexec/nut-driver-enumerator.sh --reconfigure >/dev/null || true
fi
systemctl enable nut-driver-enumerator.path nut-driver.target nut-server.service 2>/dev/null || true
systemctl restart nut-driver.target nut-server.service \
  || echo "注意: NUT の起動に失敗 (River 未接続なら、接続後にもう一度実行してください)"

step "電力値の収集 (farmverse-river3.service)"
install -d -m 755 /usr/local/lib/farmverse
install -m 755 "${SCRIPT_DIR}/farmverse-river3" /usr/local/lib/farmverse/farmverse-river3
install -m 644 "${DEPLOY_DIR}/systemd/farmverse-river3.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable farmverse-river3.service
systemctl restart farmverse-river3.service

step "確認"
ls -la /dev/farmverse-river3 || echo "NG: /dev/farmverse-river3 がない (River の USB-B を接続しているか確認)"
sleep 5
if upsc river3@127.0.0.1 battery.charge 2>/dev/null; then
  echo "OK: NUT で残量 (%) を読めた"
else
  echo "NG: NUT で読めない。journalctl -u 'nut-driver@river3' -n 30 を Claude に見せてください"
fi
systemctl --no-pager --lines=5 status farmverse-river3.service || true
echo
echo "完了しました。Telegraf への反映は Claude が deploy.sh stg で行います。"
