# X → Discord 転送BOT（常時起動版・PCやVPS用）

XアカウントのRSSフィードを定期的にチェックし、新しいツイートのURLをDiscordチャンネルに投稿します。

## 1. Discord BOTを作る

1. https://discord.com/developers/applications で「New Application」
2. 「Bot」→「Reset Token」でトークンをコピー（他人に見せない）
3. 「OAuth2」→「URL Generator」で `bot` と `applications.commands` にチェック、
   Bot Permissions は `View Channels` / `Send Messages` / `Embed Links`
4. 生成されたURLを開いてサーバーに招待

## 2. RSSフィードURLを用意する

X自体はRSSを出していないため、外部サービスでRSS化します。例:

- **RSSHub**: `https://rsshub.app/twitter/user/アカウント名`
  （公開インスタンスはX側の制限で動かないことが多いです。安定させるなら自分でRSSHubを立てて、XのCookie(`TWITTER_AUTH_TOKEN`)を設定します）
- RSS.app など、XをRSS化する有料・無料サービス

フィードに出るリンクが `x.com` / `twitter.com` / nitter 系のどれでも、自動で `LINK_DOMAIN` のURLに変換して投稿します。

## 3. 24時間動かす

どちらかを選んでください。

### A. このPCで常時動かす（Windows）

PCの電源が入っていてログインしている間、ずっと動きます。BOTが落ちても自動で再起動します。

1. Python 3.10以上をインストール（https://www.python.org/downloads/ 「Add python.exe to PATH」にチェック）
2. このフォルダでセットアップを実行:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
3. 作成された `.env` に `DISCORD_TOKEN`（と `GUILD_ID`）を記入
4. 自動起動を登録（以後、ログオン時に裏で起動）:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-autostart.ps1
   ```
5. **スリープを無効にする**: 設定 → システム → 電源 → 「スリープ」を「なし」に

- ログ: `logs\bot-日付.log`
- 停止: `Stop-ScheduledTask XFeedDiscordBot`
- 自動起動の解除: `Unregister-ScheduledTask XFeedDiscordBot`

### B. サーバー（VPS等）で動かす — PCを付けっぱなしにしたくない場合

Dockerが使えるサーバー（Oracle Cloud無料枠、さくらVPS、ConoHa など）に、このフォルダを置いて:

```bash
cp .env.example .env   # DISCORD_TOKEN を記入
docker compose up -d --build
```

`restart: unless-stopped` のため、クラッシュやサーバー再起動後も自動で立ち上がります。登録内容は `./data` に保存されます。
ログ: `docker compose logs -f`

## 4. 使い方（Discord上）

「サーバー管理」権限を持つ人が使えます。

| コマンド | 内容 |
|---|---|
| `/xfeed add rss_url:<URL> channel:#チャンネル [message:文]` | フィードを登録。登録後の新着だけが流れます |
| `/xfeed list` | 登録一覧 |
| `/xfeed remove number:<番号>` | 登録解除 |
| `/xfeed check` | 今すぐチェック |

`.env` の `GUILD_ID` を空にした場合、コマンドが出るまで時間がかかることがあります。

## 設定（.env）

| 名前 | 既定値 | 内容 |
|---|---|---|
| `DISCORD_TOKEN` | — | BOTトークン（必須） |
| `GUILD_ID` | 空 | コマンドを即時登録するサーバーID |
| `POLL_SECONDS` | 300 | チェック間隔（秒） |
| `LINK_DOMAIN` | x.com | 投稿リンクのドメイン。プレビューを綺麗に出すなら `fxtwitter.com` |
| `MAX_POSTS_PER_CHECK` | 5 | 1回で1フィードあたり投稿する上限 |
