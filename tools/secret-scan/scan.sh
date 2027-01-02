#!/usr/bin/env bash
# 秘密情報の検査 (SECURITY.md T5)。pre-push フックと CI が使う。
#
#   tools/secret-scan/scan.sh tree              # 作業ツリーの、Git が管理するファイル
#   tools/secret-scan/scan.sh commits <rev>...  # 各コミットで変わったファイルの全文 (例: commits origin/develop..HEAD)
#
# 終了コード: 0 = 該当なし、1 = 該当あり、2 = 検査を実行できない (成功にしない)
# 見つけた値は出力しない。出すのは規則名・ファイル・行番号だけ。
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
  mkdir -p "$CACHE" || fail "キャッシュを作れません: $CACHE"
  curl -fsSL --retry 3 -o "$ARCHIVE.tmp" \
    "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_${ASSET}.tar.gz" \
    || fail "gitleaks を取得できません"
  mv "$ARCHIVE.tmp" "$ARCHIVE" || fail "取得物を置けません: $ARCHIVE"
fi
# 取得済みのものも毎回照合し、照合した書庫から取り出して実行する
[[ "$(sha256 "$ARCHIVE")" == "$SHA256" ]] || fail "SHA-256 が一致しません: $ARCHIVE (消してやり直してください)"

WORK="$(mktemp -d)" || fail "作業用のディレクトリを作れません"
trap 'rm -rf "$WORK"' EXIT
tar -xzf "$ARCHIVE" -C "$WORK" gitleaks || fail "gitleaks を展開できません"

# gitleaks は実行の失敗でも 1 を返すので、「該当あり」は別の値にする
FOUND=10
# gitleaks の表示 (--verbose) は、同じ行にある別の秘密を伏せずに出すので使わない
printf '%s\n' '{{range .}}RuleID: {{.RuleID}}' 'File:   {{.File}}' 'Line:   {{.StartLine}}' '' '{{end}}' >"$WORK/report.tmpl" \
  || fail "出力の形式を書けません"
OPTS=(--report-format template --report-template "$WORK/report.tmpl" --report-path "$WORK/report.txt" --config "$ROOT/.gitleaks.toml" --redact=100 --no-banner --exit-code "$FOUND" --ignore-gitleaks-allow)

found=0
# 該当があっても続ける (漏れた値をすべて一覧にする)。実行の失敗は、すぐに終わる
run() {
  local status=0
  "$WORK/gitleaks" "$@" "${OPTS[@]}" || status=$?
  case "$status" in
    0) ;;
    "$FOUND") cat "$WORK/report.txt"; found=1 ;;
    *) fail "検査に失敗しました (gitleaks の終了コード $status)" ;;
  esac
}

case "${1:-}" in
  tree)
    # 追跡しているファイルだけを写して調べる (.env など、手元だけのファイルは読まない)
    mkdir "$WORK/tree" || fail "作業用のディレクトリを作れません"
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
    # 範囲を先に確かめる (失敗を「該当なし」にしない)
    git -C "$ROOT" rev-list "$@" >/dev/null || fail "調べる範囲が不正です: $*"
    # 差分の行だけでは、項目名と値が別の行にある形を見逃すので、変わったファイルの全文を調べる。
    # マージコミットで入った内容は、1 つ目の親との差分で拾う
    git -C "$ROOT" log --format= --raw -z --no-abbrev --no-renames --root --diff-merges=first-parent "$@" -- >"$WORK/changes" \
      || fail "変更の一覧を作れません: $*"
    mkdir "$WORK/layers" || fail "作業用のディレクトリを作れません"
    while IFS= read -r -d '' meta; do
      IFS= read -r -d '' path || fail "変更の一覧を読めません"
      read -r _old_mode mode _old_blob blob _status <<<"${meta##*:}"
      case "$mode" in 100*|120000) ;; *) continue ;; esac # 削除とサブモジュール
      # 同じパスの別の版は、別の層に置く (パスを条件にした規則と許可が、そのまま効く)
      n=0
      while :; do
        fresh=1
        [[ -d "$WORK/layers/$n" ]] && fresh=0
        if [[ ! -e "$WORK/layers/$n/$path" ]] && mkdir -p "$(dirname "$WORK/layers/$n/$path")" 2>/dev/null; then
          break
        fi
        # 新しい層では名前が衝突しないので、本当の失敗
        [[ "$fresh" -eq 1 ]] && fail "ファイルを置けません: $path"
        n=$((n + 1))
      done
      git -C "$ROOT" cat-file blob "$blob" >"$WORK/layers/$n/$path" || fail "ファイルを取り出せません: $path"
    done <"$WORK/changes"
    for layer in "$WORK/layers"/*; do
      [[ -d "$layer" ]] || continue # 変わったファイルがない
      cd "$layer"
      run dir .
    done
    ;;
  *) fail "usage: scan.sh tree | commits <rev>..." ;;
esac

if [[ "$found" -ne 0 ]]; then
  echo "secret-scan: 秘密情報らしい文字列があります (上の File と Line を確認。tools/secret-scan/README.md)" >&2
  exit 1
fi
