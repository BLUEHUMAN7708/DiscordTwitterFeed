"""GitHub Actions から定期実行される、X(RSS) → Discord Webhook 転送スクリプト。

- feeds.json に書かれたRSSフィードを取得し、新しいツイートを Discord Webhook に投稿する
- 投稿済みのIDは state.json に保存する（ワークフローがリポジトリにコミットして引き継ぐ）
- Webhook URL は GitHub Secrets に置き、feeds.json ではその Secret の名前で指定する
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlunparse

import feedparser

ROOT = Path(__file__).parent
FEEDS_FILE = ROOT / "feeds.json"
STATE_FILE = ROOT / "state.json"

SEEN_LIMIT = 200
USER_AGENT = "Mozilla/5.0 (compatible; xfeed-actions/1.0)"
TWEET_URL_RE = re.compile(r"/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d+)")


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def entry_id(entry) -> str:
    link = entry.get("link", "")
    m = TWEET_URL_RE.search(link)
    if m:
        return m.group(2)
    return entry.get("id") or link or entry.get("title", "")


def to_tweet_url(link: str, domain: str) -> str:
    m = TWEET_URL_RE.search(link)
    if not m:
        return link
    user, status_id = m.groups()
    return urlunparse(("https", domain, f"/{user}/status/{status_id}", "", "", ""))


def fetch_feed(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read()
    parsed = feedparser.parse(body)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"RSSとして解析できませんでした: {parsed.bozo_exception}")
    return parsed


def post_webhook(webhook_url: str, content: str) -> None:
    data = json.dumps({"content": content}).encode("utf-8")
    for _ in range(5):
        req = urllib.request.Request(
            webhook_url,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30):
                return
        except urllib.error.HTTPError as e:
            if e.code == 429:  # レート制限: 指定秒数待って再送
                retry = json.loads(e.read() or b"{}").get("retry_after", 2)
                time.sleep(float(retry) + 0.5)
                continue
            raise
    raise RuntimeError("Webhookのレート制限が続いたため投稿できませんでした")


def main() -> int:
    secrets = json.loads(os.getenv("SECRETS_JSON") or "{}")
    feeds = load_json(FEEDS_FILE, [])
    state: dict[str, list[str]] = load_json(STATE_FILE, {})
    defaults = {
        "link_domain": os.getenv("LINK_DOMAIN") or "x.com",
        "max_posts": int(os.getenv("MAX_POSTS_PER_CHECK") or "5"),
    }
    failures = 0

    for feed in feeds:
        url = feed["url"]
        key = f"{url} -> {feed['webhook_secret']}"
        webhook = secrets.get(feed["webhook_secret"]) or os.getenv(feed["webhook_secret"])
        if not webhook:
            print(f"[エラー] Secret '{feed['webhook_secret']}' が見つかりません ({url})")
            failures += 1
            continue

        try:
            parsed = fetch_feed(url)
        except Exception as e:
            print(f"[エラー] フィード取得失敗 {url}: {e}")
            failures += 1
            continue

        ids = [entry_id(e) for e in parsed.entries]
        if key not in state:
            # 初回: 既存のツイートは流さず既読にする
            state[key] = ids[:SEEN_LIMIT]
            print(f"[初回登録] {url}: 既存 {len(ids)} 件を既読にしました")
            continue

        seen = state[key]
        new_entries = [e for e in parsed.entries if entry_id(e) not in seen]
        if not new_entries:
            print(f"[新着なし] {url}")
            continue

        domain = feed.get("link_domain", defaults["link_domain"])
        prefix = feed.get("message", "").strip()
        to_post = list(reversed(new_entries[: feed.get("max_posts", defaults["max_posts"])]))
        posted = 0
        try:
            for entry in to_post:
                link = to_tweet_url(entry.get("link", ""), domain)
                post_webhook(webhook, f"{prefix}\n{link}" if prefix else link)
                seen.append(entry_id(entry))
                posted += 1
                time.sleep(1)
        except Exception as e:
            print(f"[エラー] 投稿失敗 {url}: {e}")
            failures += 1
        else:
            # 上限を超えて投稿しなかった古い分も既読にする
            seen.extend(entry_id(e) for e in reversed(new_entries) if entry_id(e) not in seen)
        del seen[:-SEEN_LIMIT]
        print(f"[投稿] {url}: {posted} 件")

    # 登録解除されたフィードの記録を消す
    live_keys = {f"{f['url']} -> {f['webhook_secret']}" for f in feeds}
    state = {k: v for k, v in state.items() if k in live_keys}
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return 1 if failures and failures == len(feeds) else 0


if __name__ == "__main__":
    sys.exit(main())
