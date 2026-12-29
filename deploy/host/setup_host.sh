#!/usr/bin/env bash
# FarmVerse サーバー (ThinkPad X395 / Ubuntu 26.04) のホスト初期セットアップ。
# 設計: docs/2_ServerMigration/02_サーバー構築設計.md 3 章
#
# 使い方 (ThinkPad 上で):
#   sudo bash deploy/host/setup_host.sh
#
# 何度実行しても同じ結果になる (冪等)。完了後に再起動が必要。
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "sudo で実行してください: sudo bash $0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
FILES_DIR="${SCRIPT_DIR}/files"
OPERATOR="${SUDO_USER:-junkei}"
HOSTNAME_NEW="farmverse-srv"
LAN_CIDR="${LAN_CIDR:-192.168.0.0/24}"
# 誤った値で ufw を有効にすると SSH で締め出されるため、形式を確かめてから進める
[[ "$LAN_CIDR" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}/[0-9]{1,2}$ ]] || { echo "LAN_CIDR の形式が不正です: ${LAN_CIDR}" >&2; exit 2; }
ENVS=(prod stg)

step() { echo; echo "==> $*"; }

step "ホスト名を ${HOSTNAME_NEW} に設定"
hostnamectl set-hostname "${HOSTNAME_NEW}"
if ! grep -qE "^127\.0\.1\.1\s+${HOSTNAME_NEW}\b" /etc/hosts; then
  sed -i -E "/^127\.0\.1\.1\s/d" /etc/hosts
  echo "127.0.1.1 ${HOSTNAME_NEW}" >> /etc/hosts
fi

step "パッケージのインストール"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-compose-v2 just curl jq powertop rsync
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi

step "実行ユーザー (fv-prod / fv-stg) とディレクトリ"
install -d -m 755 /opt/farmverse /srv/farmverse
install -d -m 755 /etc/farmverse
for env in "${ENVS[@]}"; do
  if ! id "fv-${env}" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "/var/lib/fv-${env}" --shell /usr/sbin/nologin "fv-${env}"
  fi
  usermod -aG dialout "fv-${env}"
  install -d -m 755 -o "fv-${env}" -g "fv-${env}" "/opt/farmverse/${env}"
  install -d -m 750 -o "fv-${env}" -g "fv-${env}" "/srv/farmverse/${env}"
done
usermod -aG dialout "${OPERATOR}"
# docker グループは root と同じ権限になるので、運用者を入れない (docs/SECURITY.md T4)
if id -nG "${OPERATOR}" | grep -qw docker; then
  gpasswd -d "${OPERATOR}" docker
fi

step "ヘッドレス化・不要サービスの停止"
systemctl set-default multi-user.target
systemctl disable xrdp xrdp-sesman 2>/dev/null || true
systemctl disable --now ModemManager 2>/dev/null || true
systemctl mask ModemManager
for svc in open-vm-tools open-iscsi multipathd whoopsie apport kdump-tools casper-md5check; do
  systemctl disable "${svc}" 2>/dev/null || true
done
systemctl disable lxd-installer.socket multipathd.socket iscsid.socket 2>/dev/null || true

step "設定ファイルの配置"
install -m 644 -D "${FILES_DIR}/etc/systemd/journald.conf.d/farmverse.conf" /etc/systemd/journald.conf.d/farmverse.conf
install -m 644 "${FILES_DIR}/etc/ssh/sshd_config.d/10-farmverse.conf" /etc/ssh/sshd_config.d/
install -m 644 "${FILES_DIR}/etc/apt/apt.conf.d/52farmverse-unattended" /etc/apt/apt.conf.d/
rm -f /etc/default/grub.d/99-farmverse.cfg
install -m 644 "${FILES_DIR}/etc/default/grub.d/zz-farmverse.cfg" /etc/default/grub.d/
install -m 644 "${FILES_DIR}/etc/modprobe.d/farmverse-btusb.conf" /etc/modprobe.d/
install -m 644 -D "${FILES_DIR}/etc/NetworkManager/conf.d/99-farmverse-wifi-powersave.conf" /etc/NetworkManager/conf.d/99-farmverse-wifi-powersave.conf
install -m 644 "${DEPLOY_DIR}/udev/70-farmverse-dongle.rules" /etc/udev/rules.d/

step "UPower: バッテリー残量が尽きる直前は PowerOff (停電時)"
sed -i -E 's/^CriticalPowerAction=.*/CriticalPowerAction=PowerOff/' /etc/UPower/UPower.conf
sed -i -E 's/^PercentageCritical=.*/PercentageCritical=10.0/' /etc/UPower/UPower.conf
sed -i -E 's/^PercentageAction=.*/PercentageAction=5.0/' /etc/UPower/UPower.conf

step "反映 (udev / journald / sshd / grub)"
udevadm control --reload-rules
udevadm trigger --subsystem-match=tty
udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=303a
systemctl restart systemd-journald
sshd -t
systemctl try-reload-or-restart ssh.service
update-grub

step "ファイアウォール (LAN からのみ許可)"
for port in 22 3000 8000 13000 18000; do
  ufw allow from "${LAN_CIDR}" to any port "${port}" proto tcp
done
# mDNS (avahi): farmverse-srv.local で名前解決できるようにする (DHCP で IP が変わっても接続できる)
ufw allow from "${LAN_CIDR}" to any port 5353 proto udp
ufw default deny incoming
ufw default allow outgoing
ufw --force enable

echo
echo "完了しました。以下を確認してから再起動してください:"
echo "  1. 別ターミナルから SSH (鍵認証) でログインできること"
echo "  2. sudo reboot"
echo "再起動後、Claude が deploy/host/check_host.sh で状態を確認します。"
echo
echo "手動で行う作業 (BIOS):"
echo "  - Config → Power → Power On with AC Attach: Enabled"
echo "  - Security → I/O Port Access: Camera / Fingerprint Reader / Microphone: Disabled"
