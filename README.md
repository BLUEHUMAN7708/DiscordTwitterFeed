# X → Discord 転送（GitHub Actions版・無料）

GitHub Actions が約5分おきにXのRSSフィードをチェックし、新しいツイートのURLを Discord の Webhook で投稿します。
自分でサーバーを用意したりPCを付けっぱなしにしたりする必要はありません。

> 常時起動型のBOT（`/xfeed` コマンド付き）は [server-bot/](server-bot/README.md) にあります。

## 仕組み

```
GitHub Actions (5分おき) → RSSフィード取得 → 新着があれば Discord Webhook に投稿
                                          → 投稿済みIDを state.json に保存してコミット
```

## セットアップ

### 1. Discord で Webhook を作る

投稿したいチャンネルの「チャンネルの編集」→「連携サービス」→「ウェブフック」→「新しいウェブフック」→「ウェブフックURLをコピー」。
（URLは投稿の鍵になります。公開しないでください）

### 2. RSSフィードのURLを用意する

X自体はRSSを出していないため、外部サービスでRSSに変換します。

- **RSSHub**: `https://rsshub.app/twitter/user/アカウント名`
  公開インスタンスはX側の制限やGitHubからのアクセス制限で動かないことが多いです。
- **RSS.app** など、XをRSSに変換するサービス（無料枠あり）。安定性はこちらの方が上です。

ブラウザでURLを開いてXML（`<rss>`や`<feed>`）が表示されれば使えます。

### 3. GitHub にリポジトリを作る

1. https://github.com/new で新しいリポジトリを作成
   - **Public（公開）を推奨**: 公開リポジトリなら Actions は無料で無制限です。
   - Private（非公開）の場合、無料枠は月2,000分です。5分おきだと足りないため、`.github/workflows/xfeed.yml` の `*/5` を `*/30`（30分おき）に変更してください。
   - 公開しても見えるのは `feeds.json` のRSSのURLだけです。Webhook URL は Secrets に入れるので公開されません。
2. このフォルダのファイルをすべてアップロード（`.github` フォルダを含めます）

### 4. Webhook URL を Secrets に登録する

リポジトリの **Settings → Secrets and variables → Actions → New repository secret**

- Name: `DISCORD_WEBHOOK_MAIN`
- Secret: 手順1でコピーした Webhook URL

### 5. feeds.json を編集する

```json
[
  {
    "url": "https://rsshub.app/twitter/user/アカウント名",
    "webhook_secret": "DISCORD_WEBHOOK_MAIN",
    "message": ""
  }
]
```

| 項目 | 内容 |
|---|---|
| `url` | RSSフィードのURL |
| `webhook_secret` | 投稿先 Webhook URL を入れた Secret の名前 |
| `message` | URLの前に付ける文（任意。例: `新しいポストです！`） |
| `link_domain` | 任意。投稿リンクのドメイン（下記） |

複数アカウントを監視するときは `{ ... }` を `,` で区切って増やします。投稿先チャンネルを分けたい場合は、Webhook を作って別名の Secret（例: `DISCORD_WEBHOOK_NEWS`）で登録してください。

### 6. 動作確認

**Actions** タブ → 「X feed to Discord」→ **Run workflow** で手動実行します。

- 初回は既存のツイートを「既読」にするだけで、何も投稿しません（ログに `[初回登録]` と出ます）。
- 以降、新しいツイートが出ると投稿されます。

## 設定（任意）

**Settings → Secrets and variables → Actions → Variables** タブで設定できます。

| 名前 | 既定値 | 内容 |
|---|---|---|
| `LINK_DOMAIN` | `x.com` | 投稿リンクのドメイン。Discordでプレビューをきれいに出すなら `fxtwitter.com` |
| `MAX_POSTS_PER_CHECK` | `5` | 1回のチェックで1フィードあたり投稿する上限 |

## 注意点

- GitHub の混雑により、実行が数分〜十数分遅れることがあります。
- 公開リポジトリで **60日間リポジトリに動きがない** と、定期実行が自動で止まります。新着ツイートがあれば `state.json` が自動でコミットされるので通常は続きますが、止まったら Actions タブから再度有効にしてください。
- 失敗したときは Actions タブの実行ログで `[エラー]` の行を確認してください。
