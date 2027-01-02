# CI/CD パイプライン

FarmVerseプロジェクトのGitHub Actions CI/CDパイプライン

---

## 📋 ワークフロー一覧

必須チェックの `required` (`required.yml`、全 PR で起動) は、[tools/ci/README.md](../tools/ci/README.md) を参照。

### 1. Host Unit Tests (`unit_tests.yml`)

**トリガー:**
- `push`: main, develop, feature/* ブランチ
- `pull_request`: main, develop ブランチ
- `workflow_dispatch`: 手動実行

**実行内容:**
- ホストマシンでのユニットテスト実行
- コード品質チェック（フォーマット、Clippy）
- テスト実行ファイルのアーティファクトアップロード

**実行時間:** 約2-3分

**ジョブ:**
1. `unit-test` - ユニットテスト実行
2. `code-quality` - コード品質チェック

---

### 2. Test Coverage Report (`test_coverage.yml`)

**トリガー:**
- `push`: main ブランチ
- `schedule`: 毎週日曜日 00:00 UTC
- `workflow_dispatch`: 手動実行

**実行内容:**
- テストカバレッジレポート生成
- バッジデータ生成
- PRへのコメント投稿（PR時）

**実行時間:** 約2-3分

---

## 🚀 使用方法

### ローカルでのテスト実行

```bash
cd devices/xiao_esp32s3_sense
./run_tests.sh
```

### GitHub Actionsでの手動実行

1. GitHubリポジトリの「Actions」タブに移動
2. 実行したいワークフローを選択
3. 「Run workflow」ボタンをクリック
4. ブランチを選択して実行

---

## 📊 ステータスバッジ

以下をREADME.mdに追加できます：

```markdown
![Unit Tests](https://github.com/junkei-okinawa/FarmVerse/actions/workflows/unit_tests.yml/badge.svg)
![Coverage](https://img.shields.io/badge/tests-23%20passing-brightgreen)
```

---

## 🔧 ワークフローの詳細

### unit_tests.yml

```yaml
jobs:
  unit-test:
    runs-on: macos-latest
    steps:
      - Checkout
      - Setup Rust
      - Run unit tests
      - Check test results
      - Upload artifacts
      
  code-quality:
    runs-on: macos-latest
    steps:
      - Checkout
      - Setup Rust
      - Check formatting
      - Run Clippy
      - Generate summary
```

### パス フィルター

以下のファイル変更時のみ実行:
- `devices/xiao_esp32s3_sense/src/**`
- `devices/xiao_esp32s3_sense/run_tests.sh`
- `.github/workflows/unit_tests.yml`

---

## 📈 テストメトリクス

### 現在のカバレッジ

| Component | Tests | Coverage |
|-----------|-------|----------|
| Voltage Calculation | 10 | 95%+ |
| MAC Address | 13 | 95%+ |
| **Total** | **23** | **95%+** |

### 目標

- Phase 1: ✅ 23 tests (完了)
- Phase 2: 🎯 40+ tests (計画中)
- Phase 3: 🎯 60+ tests (計画中)

---

## 🔍 トラブルシューティング

### ワークフローが失敗する

1. **テスト失敗:**
   - ローカルで `./run_tests.sh` を実行
   - エラーメッセージを確認
   - コードを修正してコミット

2. **フォーマットエラー:**
   ```bash
   cd devices/xiao_esp32s3_sense
   cargo fmt
   ```

3. **アーティファクトアップロード失敗:**
   - テストが正常に完了したか確認
   - `target/` ディレクトリが存在するか確認

### ワークフローがトリガーされない

1. **パスフィルター確認:**
   - 変更したファイルがパスフィルターに含まれているか
   
2. **ブランチ確認:**
   - トリガー対象のブランチにプッシュしているか

---

## 🛠️ カスタマイズ

### テストタイムアウトの変更

```yaml
- name: Run unit tests
  timeout-minutes: 10  # デフォルトは無制限
  run: |
    cd devices/xiao_esp32s3_sense
    ./run_tests.sh
```

### 異なるOSでの実行

```yaml
strategy:
  matrix:
    os: [ubuntu-latest, macos-latest, windows-latest]
runs-on: ${{ matrix.os }}
```

### 並列実行

現在は2つのジョブが並列実行されます:
- `unit-test`
- `code-quality`

---

## 📝 ベストプラクティス

1. **頻繁にテストを実行:** プッシュ前にローカルでテスト
2. **小さなコミット:** 変更を細かくコミット
3. **意味のあるコミットメッセージ:** 変更内容を明確に
4. **テストを追加:** 新機能には必ずテストを追加
5. **レビュー:** PRは必ずレビューを受ける

---

## 🔗 関連ドキュメント

- [HOST_UNIT_TESTS.md](../devices/xiao_esp32s3_sense/HOST_UNIT_TESTS.md) - ユニットテストドキュメント
- [TESTING_DOCS.md](../devices/xiao_esp32s3_sense/TESTING_DOCS.md) - テスト戦略
- [tests/docs/](../devices/xiao_esp32s3_sense/tests/docs/) - 詳細調査レポート

---

**最終更新:** 2025-11-02  
**メンテナー:** junkei-okinawa
