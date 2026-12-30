# 秘密情報の検査 (T5)

公開リポジトリに秘密情報が入らないように、[gitleaks](https://github.com/gitleaks/gitleaks) で調べる。版と SHA-256 は `scan.sh` で固定している。

## 使い方

clone ごとに 1 回、push の前の検査を有効にする。

```bash
git config core.hooksPath .githooks
```

手で調べるとき:

```bash
tools/secret-scan/scan.sh tree
tools/secret-scan/scan.sh commits origin/develop..HEAD
```

`commits` は、差分の行だけでなく、各コミットで変わったファイルの全文を調べる (項目名と値が別の行にある形のため)。そのため、触ったファイルに前からある該当も表示される。

出力するのは、規則名・ファイル・行番号だけ。どのコミットの版かは `git log --oneline <範囲> -- <ファイル>` で探す (`-p` を付けると値が画面に出る)。

## 引っかかったとき

- **本物の秘密情報:** push しない。push 済みなら、**まず無効にして再発行する** (SECURITY.md §4)
- **ダミー値:** `***YOUR TOKEN***`、`<...>`、`your_...`、`${...}` の形にする
- それでも誤検知なら、`.gitleaks.toml` の許可を狭い条件で足す (junkei の承認が必須)。行末の `gitleaks:allow` は無効にしている

## 限界

- バッククォート、`=`、`["` の直後に書いた `NAME=値` は、env の形の規則では見つけられない
- **フックを有効にしていない clone では、何も表示せずに push が通る。** `git config core.hooksPath` が `.githooks` を返すかを確かめる
- PR のマージ先を後から変えても、CI の検査は走り直さない
- フックは `git push --no-verify` で飛ばせる。`.githooks` のないブランチをチェックアウトしている間も動かない
- CI の検査は、`.github/workflows/secret-scan.yml` があるときだけ動く (ワークフローは junkei が反映する)
- `$` で始まり、残りが英字と `_` だけの値 (例: `$` + 英単語) は、変数の参照とみなして通る (gitleaks の標準の許可)
- コミットメッセージ、タグの注記、PR や issue の本文は調べない
- 規則にない形の秘密、画像などのバイナリ、サブモジュールの中は見つけられない

## テスト

```bash
uv run --no-project --with pytest pytest tools/secret-scan
```
