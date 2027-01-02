#!/usr/bin/env bash
# fvdev 専用の開発用 VM を扱う (issue #80)。管理者の権限は使わない。
#
#   dev-vm.sh install          Lima を ~/.local/ に入れる
#   dev-vm.sh create           VM を作り、Docker などを入れる
#   dev-vm.sh push [ref]       ref (省くと HEAD) のコードを VM の ~/FarmVerse に置く
#   dev-vm.sh sh [command...]  VM の中でシェルかコマンドを実行する
#   dev-vm.sh start          止まっている VM を起動する
#   dev-vm.sh stop           VM を止める (中のデータは残る)
#   dev-vm.sh delete           VM を消す (中のデータも消える)
set -euo pipefail

VERSION=2.3.2
SHA256=40fcf4757d218735382c25ac69b82eb6cff87e85f55eb476352372080d92cf51
PREFIX="${HOME}/.local/lima-${VERSION}"
LIMACTL="${PREFIX}/bin/limactl"
NAME=farmverse
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

die() { echo "$*" >&2; exit 1; }
need_lima() { [[ -x "$LIMACTL" ]] || die "Lima がありません。先に dev-vm.sh install を実行してください"; }
# ホストにしかない作業ディレクトリへ移ろうとしないように、VM の / で実行する
in_vm() { "$LIMACTL" shell --workdir=/ "$NAME" "$@"; }

case "${1:-}" in
  install)
    [[ -x "$LIMACTL" ]] && { echo "入っています: ${LIMACTL}"; exit 0; }
    tmp="$(mktemp -d)"
    trap 'rm -rf "${tmp:?}"' EXIT
    file="lima-${VERSION}-Darwin-arm64.tar.gz"
    curl -fsSL -o "${tmp}/${file}" "https://github.com/lima-vm/lima/releases/download/v${VERSION}/${file}"
    echo "${SHA256}  ${tmp}/${file}" | shasum -a 256 -c - >/dev/null || die "配布物のハッシュが一致しません"
    # 展開が途中で失敗しても「入っている」とみなさないように、確かめてから置く
    [[ ! -e "$PREFIX" ]] || die "${PREFIX} がありますが、動きません。中身を確かめて、手で片づけてください"
    mkdir "${tmp}/lima"
    tar -xzf "${tmp}/${file}" -C "${tmp}/lima"
    "${tmp}/lima/bin/limactl" --version
    mkdir -p "$(dirname "$PREFIX")"
    mv "${tmp}/lima" "$PREFIX"
    ;;
  create)
    need_lima
    "$LIMACTL" start --tty=false --name="$NAME" "${DIR}/farmverse.yaml"
    # 標準入力から流すと、中のコマンドが残りの行を読むおそれがあるので、ファイルにしてから実行する
    in_vm bash -c 'cat > /tmp/guest-setup.sh' <"${DIR}/guest-setup.sh"
    in_vm sudo bash /tmp/guest-setup.sh </dev/null
    ;;
  push)
    need_lima
    ref="${2:-HEAD}"
    commit="$(git -C "$DIR" rev-parse --verify "${ref}^{commit}")"
    # git archive は実行した場所より下しか含めないので、リポジトリの一番上で実行する
    git -C "$(git -C "$DIR" rev-parse --show-toplevel)" archive --format=tar "$commit" \
      | in_vm bash -c 'rm -rf "${HOME:?}/FarmVerse" && mkdir "$HOME/FarmVerse" && tar -xf - -C "$HOME/FarmVerse"'
    echo "VM の ~/FarmVerse に ${commit} を置きました"
    ;;
  sh)
    need_lima
    shift
    in_vm "$@"
    ;;
  start|stop)
    need_lima
    "$LIMACTL" "$1" "$NAME"
    ;;
  delete)
    need_lima
    "$LIMACTL" delete --force "$NAME"
    ;;
  *) die "usage: dev-vm.sh <install|create|push [ref]|sh [command...]|start|stop|delete>" ;;
esac
