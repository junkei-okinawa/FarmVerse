# plug-guard (仮の見張り)

`power/manager` ができるまで、ThinkPad の user サービスとして River A の残量を見て
プラグ 1 (Tapo P110M) を入り切りする。

| 条件 | 動作 |
|---|---|
| A の残量 <= 25% | プラグ 1 オン |
| A の残量 >= 40% | プラグ 1 オフ (40% は EcoFlow アプリのバックアップリザーブ) |
| A の残量が 2 分以上読めない | プラグ 1 オン |

A はアプリの放電下限 (5%) で出力を止め、ThinkPad への給電が切れる。

## プラグの探し方

ルーターが IP を固定できないので MAC アドレスで探す (前回の IP、ARP 表、サブネット全体の順)。
5 分ごとに応答を確かめるので、IP の変化は残量が減る前に分かる。

## 通知 (Slack)

応答なし、操作の失敗、残量 20% 以下、残量が読めない、ThinkPad のバッテリー駆動を通知する。
送れないときは残して送り直す。ThinkPad 自体が止まった場合は通知できない。

## 設置

```bash
uv tool install python-kasa==0.13.0
install -m 755 farmverse-plug-guard ~/bin/
install -m 644 farmverse-plug-guard.service ~/.config/systemd/user/
# ~/.config/farmverse/tapo.env   : TAPO_EMAIL, TAPO_PASSWORD (0600)
# ~/.config/farmverse/notify.env : SLACK_WEBHOOK_URL (0600)
systemctl --user daemon-reload && systemctl --user restart farmverse-plug-guard
```

## テスト

```bash
uv run --with pytest pytest power/guard/tests
```

## 月次の見直し

毎月 1 日 8:05 に `monthly_report.py` が前月の記録を集計し、Google カレンダー「FarmVerse」の
「FarmVerse 電源の月次見直し」(毎月 2 日以降の最初の土曜) の説明欄へ追記する。

初回だけ ThinkPad で次を実行し、表示されたサービスアカウントにカレンダーを
「すべての予定の詳細の変更や表示ができます」で共有する (sudo が要るのは gcloud の導入だけ)。

```bash
sudo snap install google-cloud-cli --classic
gcloud auth login --no-launch-browser
bash calendar-setup.sh <カレンダー ID>
uv run calendar_check.py
gcloud auth revoke
```

タイマーの設置:

```bash
install -m 644 monthly_report.py ~/bin/farmverse-monthly-report.py
install -m 644 farmverse-monthly-report.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now farmverse-monthly-report.timer
```
