# 必須チェック (#73)

全 PR で起動し、変更のある部分のテストだけを動かす。テストの必須チェックは `required` の 1 つ。秘密情報の検査は別なので、ruleset では `secret-scan` も必須にする。

## ruleset の設定 (junkei)

1. このワークフローが `develop` に入ったら、`develop` で `required` と `secret-scan` を必須にする
2. `staging`・`main` に入ったら、その 2 つのブランチにも広げる。ワークフローがないうちに必須にすると、hotfix が待ちのままになる

#73 は、2 のあとに次の 2 つが終わるまで閉じない。

- 失敗する試しの PR がマージできないことを、junkei が確かめる
- `SECURITY.md` の T2 の状態を、別の PR で直す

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

`tools/ci/required.yml` を直した PR には、マージ前に junkei がコピーのコミットを足す。2 つの内容が違うと、テストが失敗する。

## テストを足すとき

`judge.py` の `SUITES` と、`required.yml` のジョブ・`outputs`・`needs` に足す。テストが別のディレクトリを読むときは、そのパスも `SUITES` に足す (足さないと、そこだけの変更ではテストが動かない)。

## 限界

- `deploy/host/tests/test_backup.py` の InfluxDB を使う 13 件は、CI では省略される。開発用の VM (`tools/dev-vm/`) か、手元で確かめる
- `devices/xiao_esp32s3_sense` は `run_tests.sh` が動かすモジュールだけを確かめる。`app_controller` は依存が要るため省略され、失敗にもならない
- ビルドが ESP32 の環境を要る部分 (機体のファームウェア全体) は、確かめていない
- `devices/` (`m5stack_unit_cam` の本体を除く) と `server/usb_cdc_receiver` の `Cargo.lock` は固定していないので、依存の更新で突然失敗することがある (SECURITY.md T8)

## 手元で確かめる

```bash
uv run --no-project --with pytest pytest tools/ci
```
