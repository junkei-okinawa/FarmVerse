#!/usr/bin/env bash
# 秘密情報の検査 (SECURITY.md T5)。pre-push フックと CI が使う。
#
#   tools/secret-scan/scan.sh tree              # 作業ツリーの、Git が管理するファイル
#   tools/secret-scan/scan.sh commits <rev>...  # コミットの差分 (例: commits origin/develop..HEAD)
#
# 終了コード: 0 = 該当なし、1 = 該当あり、2 = 検査を実行できない (成功にしない)
# 見つけた値は出力しない (--redact)。
set -euo pipefail

VERSION=8.30.1

fail() { echo "secret-scan: $*" >&2; exit 2; }

# 版と SHA-256 を固定して取得する。値は GitHub のリリースの資産のダイジェスト
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) ASSET=darwin_arm64; SHA256=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5 ;;
  Darwin-x86_64) ASSET=darwin_x64; SHA256=dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709 ;;
  Linux-x86_64) ASSET=linux_x64; SHA256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
  Linux-aarch64) ASSET=linux_arm64; SHA256=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080 ;;
  *) fail "対応していない環境です: $(uname -s)-$(uname -m)" ;;
esac

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | awk '{print $1}'
}

ROOT="$(git rev-parse --show-toplevel)" || fail "Git の作業ツリーで実行してください"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/farmverse/gitleaks-${VERSION}-${ASSET}"
ARCHIVE="$CACHE/gitleaks.tar.gz"
if [[ ! -f "$ARCHIVE" ]]; then
  mkdir -p "$CACHE"
  curl -fsSL --retry 3 -o "$ARCHIVE.tmp" \
    "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_${ASSET}.tar.gz" \
    || fail "gitleaks を取得できません"
  mv "$ARCHIVE.tmp" "$ARCHIVE"
fi
# 取得済みのものも毎回照合し、照合した書庫から取り出して実行する
[[ "$(sha256 "$ARCHIVE")" == "$SHA256" ]] || fail "SHA-256 が一致しません: $ARCHIVE (消してやり直してください)"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
tar -xzf "$ARCHIVE" -C "$WORK" gitleaks || fail "gitleaks を展開できません"

OPTS=(--config "$ROOT/.gitleaks.toml" --redact=100 --no-banner --verbose --exit-code 1 --ignore-gitleaks-allow)

run() {
  local status=0
  "$WORK/gitleaks" "$@" "${OPTS[@]}" || status=$?
  case "$status" in
    0) ;;
    1) echo "secret-scan: 秘密情報らしい文字列があります (上の File と Line を確認。tools/secret-scan/README.md)" >&2; exit 1 ;;
    *) fail "検査に失敗しました (gitleaks の終了コード $status)" ;;
  esac
}

case "${1:-}" in
  tree)
    # 追跡しているファイルだけを写して調べる (.env など、手元だけのファイルは読まない)
    mkdir "$WORK/tree"
    git -C "$ROOT" ls-files -z | while IFS= read -r -d '' f; do
      [[ -f "$ROOT/$f" && ! -L "$ROOT/$f" ]] || continue
      mkdir -p "$WORK/tree/$(dirname "$f")" && cp "$ROOT/$f" "$WORK/tree/$f" || fail "作業ツリーを写せません: $f"
    done || fail "作業ツリーを写せません"
    cd "$WORK/tree"
    run dir .
    ;;
  commits)
    shift
    [[ $# -gt 0 ]] || fail "調べる範囲を指定してください"
    # gitleaks は git log の失敗を成功にすることがあるので、範囲を先に確かめる
    git -C "$ROOT" rev-list "$@" >/dev/null || fail "調べる範囲が不正です: $*"
    # マージコミットで入った内容 (競合の解決など) も、1 つ目の親との差分として調べる
    run git "$ROOT" --log-opts="--diff-merges=first-parent $*"
    ;;
  *) fail "usage: scan.sh tree | commits <rev>..." ;;
esac
