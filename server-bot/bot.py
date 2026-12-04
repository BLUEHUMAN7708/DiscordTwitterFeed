"""X(Twitter)のRSSフィードを監視し、新しいツイートをDiscordチャンネルに流すBOT。

設定は data/feeds.json に保存され、スラッシュコマンド /xfeed で管理する。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import aiohttp
import discord
import feedparser
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "")
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "300"))
# 投稿するリンクのドメイン。Discordで埋め込みを綺麗に出したい場合は fxtwitter.com 等を指定
LINK_DOMAIN = os.getenv("LINK_DOMAIN", "x.com").strip()
# 1回のチェックで1フィードあたり投稿する最大件数（溜まっていた場合の連投防止）
MAX_POSTS_PER_CHECK = int(os.getenv("MAX_POSTS_PER_CHECK", "5"))
# GUILD_ID を指定するとそのサーバーに即時コマンド登録（未指定ならグローバル登録・反映に時間がかかる場合あり）
GUILD_ID = os.getenv("GUILD_ID", "").strip()

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).parent / "data"))
FEEDS_FILE = DATA_DIR / "feeds.json"
SEEN_LIMIT = 200  # フィードごとに覚えておく既読IDの数

log = logging.getLogger("xfeed")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

TWEET_URL_RE = re.compile(r"/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d+)")


# ---------------------------------------------------------------- 保存データ

def load_feeds() -> list[dict]:
    if FEEDS_FILE.exists():
        return json.loads(FEEDS_FILE.read_text(encoding="utf-8"))
    return []


def save_feeds(feeds: list[dict]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp = FEEDS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(feeds, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FEEDS_FILE)


# ---------------------------------------------------------------- フィード処理

def entry_id(entry) -> str:
    """エントリの一意なID。ツイートURLが取れればツイートIDを使う。"""
    link = entry.get("link", "")
    m = TWEET_URL_RE.search(link)
    if m:
        return m.group(2)
    return entry.get("id") or link or entry.get("title", "")


def to_tweet_url(link: str) -> str:
    """nitter等のリンクも含め、LINK_DOMAIN のツイートURLに変換する。"""
    m = TWEET_URL_RE.search(link)
    if not m:
        return link
    user, status_id = m.groups()
    return urlunparse(("https", LINK_DOMAIN, f"/{user}/status/{status_id}", "", "", ""))


async def fetch_feed(session: aiohttp.ClientSession, url: str):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        resp.raise_for_status()
        body = await resp.read()
    parsed = feedparser.parse(body)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"RSSとして解析できませんでした: {parsed.bozo_exception}")
    return parsed


# ---------------------------------------------------------------- BOT本体

class XFeedBot(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.feeds: list[dict] = load_feeds()
        self.lock = asyncio.Lock()
        self.http_session: aiohttp.ClientSession | None = None

    async def setup_hook(self) -> None:
        self.http_session = aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0 (xfeed-discord-bot)"})
        self.tree.add_command(xfeed_group)
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        self.poll.change_interval(seconds=POLL_SECONDS)
        self.poll.start()

    async def close(self) -> None:
        if self.http_session:
            await self.http_session.close()
        await super().close()

    async def on_ready(self) -> None:
        log.info("ログインしました: %s (監視フィード数: %d)", self.user, len(self.feeds))

    @tasks.loop(seconds=300)
    async def poll(self) -> None:
        async with self.lock:
            for feed in self.feeds:
                try:
                    await self.check_feed(feed)
                except Exception as e:  # 1フィードの失敗で全体を止めない
                    log.warning("フィード取得失敗 %s: %s", feed["url"], e)
            save_feeds(self.feeds)

    @poll.before_loop
    async def before_poll(self) -> None:
        await self.wait_until_ready()

    async def check_feed(self, feed: dict) -> None:
        parsed = await fetch_feed(self.http_session, feed["url"])
        seen: list[str] = feed.setdefault("seen", [])
        new_entries = [e for e in parsed.entries if entry_id(e) not in seen]
        if not new_entries:
            return

        channel = self.get_channel(feed["channel_id"]) or await self.fetch_channel(feed["channel_id"])
        # フィードは新しい順なので、古い順に投稿する
        to_post = list(reversed(new_entries[:MAX_POSTS_PER_CHECK]))
        for entry in to_post:
            await channel.send(format_message(feed, entry))
            await asyncio.sleep(1)

        # 投稿しなかった分も既読扱いにする
        seen.extend(entry_id(e) for e in reversed(new_entries))
        del seen[:-SEEN_LIMIT]
        log.info("%s: %d件投稿", feed["url"], len(to_post))


def format_message(feed: dict, entry) -> str:
    url = to_tweet_url(entry.get("link", ""))
    prefix = feed.get("message", "").strip()
    return f"{prefix}\n{url}" if prefix else url


client = XFeedBot()


# ---------------------------------------------------------------- スラッシュコマンド

xfeed_group = app_commands.Group(
    name="xfeed",
    description="XのRSSフィード転送の設定",
    default_permissions=discord.Permissions(manage_guild=True),
    guild_only=True,
)


@xfeed_group.command(name="add", description="RSSフィードを追加し、指定チャンネルに転送する")
@app_commands.describe(
    rss_url="監視するRSSのURL（例: RSSHub の https://rsshub.app/twitter/user/アカウント名）",
    channel="投稿先のチャンネル",
    message="投稿時にURLの前に付ける文（任意）",
)
async def xfeed_add(
    interaction: discord.Interaction,
    rss_url: str,
    channel: discord.TextChannel,
    message: str = "",
) -> None:
    await interaction.response.defer(ephemeral=True)
    if urlparse(rss_url).scheme not in ("http", "https"):
        await interaction.followup.send("URLは http:// か https:// で始めてください。")
        return

    try:
        parsed = await fetch_feed(client.http_session, rss_url)
    except Exception as e:
        await interaction.followup.send(f"フィードを取得できませんでした: {e}")
        return

    async with client.lock:
        if any(f["url"] == rss_url and f["channel_id"] == channel.id for f in client.feeds):
            await interaction.followup.send("そのフィードはすでにこのチャンネルに登録されています。")
            return
        # 既存のツイートは既読にして、登録後の新着だけを流す
        client.feeds.append({
            "url": rss_url,
            "channel_id": channel.id,
            "guild_id": interaction.guild_id,
            "message": message,
            "seen": [entry_id(e) for e in parsed.entries][:SEEN_LIMIT],
        })
        save_feeds(client.feeds)

    title = parsed.feed.get("title", rss_url)
    await interaction.followup.send(f"登録しました: **{title}** → {channel.mention}\n以降の新着ツイートが投稿されます。")


@xfeed_group.command(name="list", description="このサーバーで登録中のフィード一覧")
async def xfeed_list(interaction: discord.Interaction) -> None:
    mine = [(i, f) for i, f in enumerate(client.feeds) if f.get("guild_id") == interaction.guild_id]
    if not mine:
        await interaction.response.send_message("登録されているフィードはありません。", ephemeral=True)
        return
    lines = [f"`{n}`. <#{f['channel_id']}> ← {f['url']}" for n, (_, f) in enumerate(mine, 1)]
    await interaction.response.send_message("\n".join(lines), ephemeral=True, suppress_embeds=True)


@xfeed_group.command(name="remove", description="フィードの登録を解除する（番号は /xfeed list で確認）")
@app_commands.describe(number="/xfeed list に表示された番号")
async def xfeed_remove(interaction: discord.Interaction, number: int) -> None:
    async with client.lock:
        mine = [i for i, f in enumerate(client.feeds) if f.get("guild_id") == interaction.guild_id]
        if not 1 <= number <= len(mine):
            await interaction.response.send_message("番号が正しくありません。", ephemeral=True)
            return
        removed = client.feeds.pop(mine[number - 1])
        save_feeds(client.feeds)
    await interaction.response.send_message(
        f"解除しました: {removed['url']}", ephemeral=True, suppress_embeds=True
    )


@xfeed_group.command(name="check", description="今すぐ新着をチェックする")
async def xfeed_check(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    await client.poll.coro(client)
    await interaction.followup.send("チェックしました。")


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN が設定されていません。.env を確認してください。")
    client.run(TOKEN, log_handler=None)
