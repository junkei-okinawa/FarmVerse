# 必須チェック (#73)

全 PR で起動し、変更のある部分のテストだけを動かす。ruleset で必須にするのは `required` の 1 つだけ。

```mermaid
flowchart TB
    S["select: 変更のあるテストを選ぶ"] --> T["選ばれたテストだけを動かす"]
    T --> R["required: 選んだものは成功、選ばないものは省略を確かめる"]
```

## ワークフローの反映 (junkei)

App は `.github/workflows/` を push できないので、`required.yml` は junkei がコピーする。

```bash
cp tools/ci/required.yml .github/workflows/required.yml
```

`required.yml` を直すときは、2 つを同じ内容にする。

## テストを足すとき

`judge.py` の `SUITES` と、`required.yml` のジョブ・`outputs`・`needs` に足す。テストが別のディレクトリを読むときは、そのパスも `SUITES` に足す (足さないと、そこだけの変更ではテストが動かない)。

## 限界

- `deploy/host/tests/test_backup.py` の InfluxDB を使う 13 件は、CI では省略される。開発用の VM (`tools/dev-vm/`) か、手元で確かめる
- ビルドが ESP32 の環境を要る部分 (機体のファームウェア全体) は、確かめていない
- `devices/` の `Cargo.lock` は固定していないので、依存の更新で突然失敗することがある (SECURITY.md T8)

## 手元で確かめる

```bash
uv run --no-project --with pytest pytest tools/ci
```
