#!/usr/bin/env bash
# FarmVerse サーバーのホスト状態を確認する (sudo 不要)。
# 使い方: bash deploy/host/check_host.sh
set -uo pipefail

ok=0; ng=0
check() {
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then
    printf "  [OK] %s\n" "$label"; ok=$((ok + 1))
  else
    printf "  [NG] %s\n" "$label"; ng=$((ng + 1))
  fi
}
usb_power_of() {
  local serial="$1"
  for dev in /sys/bus/usb/devices/*; do
    [[ -f "$dev/serial" && "$(cat "$dev/serial")" == "$serial" ]] && cat "$dev/power/control" && return
  done
  return 1
}

echo "== ホスト"
check "hostname = farmverse-srv" test "$(hostname)" = farmverse-srv
check "default target = multi-user" test "$(systemctl get-default)" = multi-user.target
check "ModemManager が masked" test "$(systemctl is-enabled ModemManager 2>/dev/null)" = masked
check "failed ユニットなし" bash -c 'test -z "$(systemctl --failed --no-legend)"'
check "crashkernel 予約なし" bash -c '! grep -q crashkernel= /proc/cmdline'
check "uv / docker / just がインストール済み" bash -c 'command -v uv && command -v docker && command -v just'

echo "== ユーザー・ディレクトリ"
for env in prod stg; do
  check "fv-${env} が dialout に所属" bash -c "id -nG fv-${env} | grep -qw dialout"
  check "/srv/farmverse/${env} が存在" test -d "/srv/farmverse/${env}"
done
check "$(whoami) が docker / dialout に所属" bash -c 'id -nG | grep -qw docker && id -nG | grep -qw dialout'

echo "== 電源"
check "TLP 設定が配置済み" test -f /etc/tlp.d/50-farmverse.conf
check "UPower CriticalPowerAction=PowerOff" grep -q '^CriticalPowerAction=PowerOff' /etc/UPower/UPower.conf
check "Wi-Fi 省電力 off" bash -c 'iw dev wlp1s0 get power_save | grep -q off'
check "BT の USB 自動サスペンド無効" bash -c 'grep -qx N /sys/module/btusb/parameters/enable_autosuspend'

echo "== ドングル"
for env in prod stg; do
  case $env in prod) serial="24:EC:4A:CA:91:44" ;; stg) serial="24:EC:4A:CA:5E:BC" ;; esac
  if [[ -e "/dev/farmverse-dongle-${env}" ]]; then
    check "/dev/farmverse-dongle-${env} が存在" true
    check "${env} ドングルの USB 自動サスペンド無効 (power/control=on)" test "$(usb_power_of "$serial")" = on
  else
    printf "  [--] /dev/farmverse-dongle-%s は未接続\n" "$env"
  fi
done

echo "== ポタ電 (River 3 Plus)"
if [[ -e /dev/farmverse-river3 ]]; then
  check "farmverse-river3.service が稼働" systemctl is-active --quiet farmverse-river3.service
  check "NUT で残量を読める" bash -c 'upsc river3@127.0.0.1 battery.charge >/dev/null 2>&1'
  check "nut-monitor が masked (自動シャットダウンしない)" test "$(systemctl is-enabled nut-monitor 2>/dev/null)" = masked
else
  printf "  [--] /dev/farmverse-river3 は未接続\n"
fi

echo "== セキュリティ"
check "sshd: パスワード認証無効" test -f /etc/ssh/sshd_config.d/10-farmverse.conf
check "unattended-upgrades 自動再起動設定" test -f /etc/apt/apt.conf.d/52farmverse-unattended

echo
echo "OK: ${ok}  NG: ${ng}"
[[ $ng -eq 0 ]]
