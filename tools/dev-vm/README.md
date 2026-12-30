# 開発用の VM

`fvdev` ユーザー専用の Ubuntu 26.04 の VM。docker と systemd を使う手順を、ThinkPad に入れる前に試す (issue #80)。

```mermaid
flowchart TB
    CC["fvdev の Claude Code"] -->|dev-vm.sh| VM["VM (fvdev の権限で動く。ホストの共有なし)"]
    CC -->|dev-vm.sh push| VM
    VM --> ST["stg と同じスクリプト・systemd・Docker<br/>値はダミー"]
```

## 守ること

- **本番の秘密情報・本番の通知先を入れない。** VM にはダミーの値だけを置く
- `farmverse.yaml` の `mounts: []` と `ssh` の設定を変えない。junkei ユーザーのファイルと鍵に届かないようにするため
- VM からは家の LAN に届く (分離されない)。LAN の機器に向けた操作はしない
- VM のポートは Mac の `127.0.0.1` に出る。同じ Mac の別のユーザーから見える
- `SLACK_WEBHOOK_URL` が空でも、Grafana は Slack のダミーの URL に送ろうとして失敗する (外への通信が出る)

## 使い方

```bash
tools/dev-vm/dev-vm.sh install            # 初回。Lima を ~/.local/ に入れる (ハッシュを照合する)
tools/dev-vm/dev-vm.sh create             # VM を作り、Docker などを入れる
tools/dev-vm/dev-vm.sh push <ref>         # そのコミットのコードを VM の ~/FarmVerse に置く (未コミットの変更は入らない)
tools/dev-vm/dev-vm.sh sh                 # VM のシェル
tools/dev-vm/dev-vm.sh stop               # 使い終わったら止める (メモリを空ける)
tools/dev-vm/dev-vm.sh start              # 止まっていたら起動する (Mac の再起動後など)
tools/dev-vm/dev-vm.sh delete             # 消す
```

VM の中で、stg と同じ手順を実行する。VM にはバッテリーがないので、ホスト監視は切る。

```bash
cd ~/FarmVerse
sudo bash deploy/host/bootstrap_env.sh stg
sudo sed -i '/^COMPOSE_PROFILES=/d' /etc/farmverse/stg.env
sudo bash deploy/host/install_stack.sh stg
```

- スクリプトを標準入力から流さない (`bash -s <` は、中の `docker compose exec` が残りの行を読んでしまう)。ファイルに置いて実行する

## 確かめられないこと

USB ドングル、内蔵 BT、TLP・ufw・UPower などの実機の設定、x86_64 固有の動き (VM は arm64)、性能。これらは stg で確かめる。
uv を入れていないので、アプリのデプロイ (`deploy/deploy.sh`、`farmverse-deploy`) と、受信や viewer の systemd ユニットはまだ試せない。

## 版を上げるとき

Lima の版とハッシュは `dev-vm.sh`、Ubuntu の image と digest は `farmverse.yaml` で固定している。依存の更新なので、junkei の承認が必要。
