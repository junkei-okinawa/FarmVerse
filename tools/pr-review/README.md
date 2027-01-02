# pr-review

PR を、実装とは別のセッションの Claude にレビューさせる ([issue #68](https://github.com/junkei-okinawa/FarmVerse/issues/68)。[home-power](https://github.com/junkei-okinawa/home-power/tree/c04995d/tools/pr-review) のコミット `c04995d` からコピーした)。
Claude は読むだけで、GitHub への書き込みはスクリプトが行う。コード・ブランチは変えない。Approve とマージはしない。

## 使い方 (実装側のセッションが実行する)

```bash
uv run --script tools/pr-review/review.py <PR番号>            # 次の段階を実行する
uv run --script tools/pr-review/review.py <PR番号> --status   # 次にすることを見るだけ
```

PR を作ったあと、push したあと、返信したあとに実行する。junkei の指示は要らない。

```mermaid
flowchart TB
    SO["Sonnet レビュー"] -->|"must / recommend あり"| FIX["実装側: 直して push、または理由を返信"]
    FIX --> SO
    SO -->|"nits だけ / 0 件"| OP["Opus 全体チェック"]
    OP -->|"must / recommend あり"| FIX
    OP -->|"nits だけ / 0 件"| REQ["junkei に承認を依頼するコメント"]
```

| 終了コード | 意味 | すること |
|---|---|---|
| 0 | 承認を依頼した。承認が不要で、承認者のコメントもない PR は、依頼せずに終わる (`--status` では次の段階を表示した) | junkei の承認を待つ |
| 1 | 失敗。何も投稿していないか、投稿の途中で止まった | 表示された理由と PR を確かめる |
| 2 | 指摘がある | 直して push するか、直さない理由をスレッドに返信して、もう一度実行する |
| 3 | 上限 (Sonnet 6 回、Opus 2 回) | junkei に相談する |

- 承認者 (junkei) が行に付けたコメント (ほかの人のスレッドへの返信を含む) には、直して push するか返信する。コメントより前の日時のコミットを push しても、対応に数えない。どちらもないと終了コード 2。承認者のスレッドは道具が返信も解決もしない
- 承認者がコメントしたら、Sonnet からレビューし直し、上限は数え直す
- スレッドは自分で解決しない。次のレビューが確かめて解決する。行に付けられない指摘を直さないときは、PR にコメントする
- nits だけのためには push しない
- 返信や解決が途中で失敗したら、もう一度実行する (同じモデルでレビューし直す。上限の回数に数える)
- 有効なレビューは、投稿者がレビュー用 App のものだけ
- GitHub の読み取りとスレッドの解決には、App の名義で動く `~/.local/bin/gh` を使う (なければ失敗する)
- `develop` にある版だけが動く。違う版の扱いは、次の「道具を変えるとき」
- レビューの基準は、PR のマージ先 (`develop`・`staging`・`main`) の版のルールを読む
- 承認者は、`main` の `docs/RELEASE.md`「承認者の一覧」から読む

## 承認を依頼する PR

次のどれかに当たる PR だけ、依頼する。

- マージ先が `main`
- CODEOWNERS に当たるファイルを変えている (名前を変える前も含む)
- `needs-owner` ラベルがある
- マージ先の ruleset が、承認を 1 件以上必須にしている (今はすべての PR が当たる)

この 4 つに当たらなくても、承認者がコメントした PR と、承認者の未解決スレッドがある PR は、同じコメントで知らせる。

## 道具を変えるとき

道具を直している間は、`develop` と違う版を `--allow-unmerged` で動かす。

- ブランチ名を `tool/` で始め、`tools/pr-review/` を変える PR にする。この 2 つがそろわない PR には、`--allow-unmerged` で投稿できない (終了コード 1)
- `--status` と `--dry-run sonnet` は投稿しないので、どのブランチでも使える
- `--allow-unmerged` で投稿したレビューには、本文に「origin/develop との一致を確かめずに実行」と表示される
- 道具を直さない PR では、`--allow-unmerged` を使わず、`develop` の版で実行する

これはうっかりを防ぐもので、強制ではない。条件を確かめるコードも、ブランチの版が実行される。

## コピー元との違い

`review.py` は「共通の部分」だが、次の点を直した。`review.py` の不具合を直したら、home-power にも当てはまるかを PR に書く。

- 道具の版を `origin/develop` と比べる (`TRUSTED`)
- ルールを、PR のマージ先から読む。マージ先が `custom.py` の `BASES` にない PR は、レビューしない
- 承認の要否の判定に、ruleset とマージ先の CODEOWNERS を渡す

## 限界

- 実装側も同じ `fvdev` ユーザーなので、レビュー用の鍵を読める。「実装側にはレビューを作れない」という保証はない
- `/code-review` スキルは使わない (読み取りだけにするため)

## 最初の設定 (junkei)

GitHub App `farmverse-claude-review` (Pull requests: Read and write、Contents: Read-only) を、このリポジトリにインストールする。
`fvdev` の `~/.config/farmverse/pr-review.env` (`APP_ID`、`PRIVATE_KEY`) と鍵を使う (どちらも 0600)。
鍵はリポジトリに置かず、チャット・issue・PR に貼らない。

## テスト

```bash
cd tools/pr-review && uv run --python '>=3.11' python -m unittest
```

ダミーの `gh`・`claude`・App を使う。実物で確かめたことは PR に書く。
