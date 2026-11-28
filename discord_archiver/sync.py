from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .cdn import avatar_url, custom_emoji_of, emoji_url, member_avatar_url, people_of, sticker_suffix, sticker_url
from .channel_index import THREAD_TYPES
from .discord import DiscordError, snowflake_at
from .store import message_version

MESSAGE_CHANNEL_TYPES = {0, 1, 2, 3, 5, 13} | THREAD_TYPES
THREAD_PARENT_TYPES = {0, 5, 15, 16}
IMAGE_SIZE = "?size=128"


def media_of(message, guild_id=None):
    for attachment in message.get("attachments", []):
        yield attachment["url"], ".bin"
    for embed in message.get("embeds", []):
        for kind in ("image", "thumbnail", "video"):
            media = embed.get(kind) or {}
            url = media.get("proxy_url") or (media.get("url") if kind != "video" else None)
            if url and url.startswith("http"):
                yield url, ".bin"
    for sticker in message.get("sticker_items", []):
        yield sticker_url(sticker), sticker_suffix(sticker)
    for user, member in people_of(message):
        for url in (avatar_url(user), member_avatar_url(guild_id, user, member)):
            if url:
                yield url + IMAGE_SIZE, ".png"
    for emoji_id, animated in custom_emoji_of(message):
        yield emoji_url(emoji_id, animated) + IMAGE_SIZE, ".png"


class Syncer:
    def __init__(self, discord, archive, media, recheck_days=3, with_media=True, log=print, now=None):
        self.discord = discord
        self.archive = archive
        self.media = media
        self.with_media = with_media
        self.log = log
        self.now = now or datetime.now(timezone.utc)
        self.window_start = snowflake_at(self.now - timedelta(days=recheck_days))
        self.active_threads = {}
        self.account = None

    def sync(self, target_id):
        try:
            channel = self.discord.get(f"/channels/{target_id}")
        except DiscordError as error:
            if error.status != 404:
                raise
            return self.sync_guild(self.discord.get(f"/guilds/{target_id}"))
        return self.sync_channel(channel)

    def sync_guild(self, guild):
        for channel in sorted(self.discord.get(f"/guilds/{guild['id']}/channels"), key=lambda c: int(c["id"])):
            if channel["type"] not in MESSAGE_CHANNEL_TYPES | THREAD_PARENT_TYPES:
                self.archive.record_channel(channel)
                continue
            try:
                self.sync_channel(channel)
            except DiscordError as error:
                if error.status != 403:
                    raise
                self.archive.record_channel(channel)
                self.log(f"{channel['name']}: no access")

    def account_id(self):
        if self.account is None:
            self.account = self.discord.get("/users/@me")["id"]
        return self.account

    def sync_channel(self, channel):
        self.archive.record_channel(channel, self.account_id() if channel["type"] == 1 else None)
        if channel["type"] in MESSAGE_CHANNEL_TYPES:
            self.sync_messages(channel)
        if channel["type"] in THREAD_PARENT_TYPES:
            self.sync_threads(channel)

    def sync_messages(self, channel):
        channel_id = channel["id"]
        state = self.archive.state(channel_id)
        last_id = int(state.get("last_id", 0))
        recent = state.get("recent")
        stored = None
        if recent is None:
            stored = self.archive.latest_versions(channel_id)
            recent = {key: value for key, value in stored.items() if int(key) > self.window_start}
        already_deleted = {row["id"] for row in self.archive.deleted(channel_id)}

        fetched, new, edited = {}, [], 0
        for message in self.discord.messages_after(channel_id, min(last_id, self.window_start)):
            version = message_version(message)
            fetched[message["id"]] = version
            if int(message["id"]) > last_id:
                new.append(message)
                continue
            known = recent.get(message["id"])
            if known is None:
                if stored is None:
                    stored = self.archive.latest_versions(channel_id)
                known = stored.get(message["id"])
            if known != version:
                new.append(message)
                edited += known is not None

        noticed = self.now.isoformat()
        gone = sorted((key for key in recent if int(key) > self.window_start and key not in fetched
                       and key not in already_deleted), key=int)
        downloaded = self.download_media(new, channel.get("guild_id"))
        self.archive.append_messages(channel_id, new)
        self.archive.append_deleted(channel_id, [{"id": key, "noticed": noticed} for key in gone])
        if channel["type"] in THREAD_TYPES and (new or not state):
            self.save_thread_members(channel_id)

        if fetched:
            state["last_id"] = str(max(last_id, *map(int, fetched)))
        state["recent"] = {key: value for key, value in fetched.items() if int(key) > self.window_start}
        self.archive.save_state(channel_id, state)
        if new or gone:
            counts = [(len(new) - edited, "new"), (edited, "edited"), (len(gone), "deleted"), (downloaded, "media")]
            self.log(f"{channel.get('name', channel_id)}: " + ", ".join(f"{n} {label}" for n, label in counts if n))

    def save_thread_members(self, thread_id):
        try:
            self.archive.save_members(thread_id, self.discord.thread_members(thread_id))
        except DiscordError as error:
            if error.status != 403:
                raise

    def download_media(self, messages, guild_id):
        if not self.with_media:
            return 0
        wanted = {}
        for message in messages:
            for url, suffix in media_of(message, guild_id):
                if not self.media.has(url):
                    wanted.setdefault(url, suffix)
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda item: self.media.download(*item), wanted.items()))
        self.media.record(rows)
        return sum(row["status"] == "saved" for row in rows)

    def guild_active_threads(self, guild_id):
        if guild_id not in self.active_threads:
            self.active_threads[guild_id] = self.discord.get(f"/guilds/{guild_id}/threads/active")["threads"]
        return self.active_threads[guild_id]

    def sync_threads(self, channel):
        state = self.archive.state(channel["id"])
        first_scan = not state.get("threads_scanned")
        active = {thread["id"]: thread for thread in self.guild_active_threads(channel["guild_id"])
                  if thread.get("parent_id") == channel["id"]}
        threads = dict(active)
        for kind in ("public", "private"):
            try:
                for thread in self.discord.archived_threads(channel["id"], kind, all_pages=first_scan):
                    threads.setdefault(thread["id"], thread)
            except DiscordError as error:
                if error.status != 403:
                    raise
        for thread in sorted(threads.values(), key=lambda t: int(t["id"])):
            thread_state = self.archive.state(thread["id"])
            if thread["id"] in active or thread.get("last_message_id") != thread_state.get("last_id"):
                self.sync_channel(thread)
            else:
                self.archive.record_channel(thread)
        state = self.archive.state(channel["id"])
        state["threads_scanned"] = True
        self.archive.save_state(channel["id"], state)
