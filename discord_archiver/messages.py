from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from .cdn import avatar_url, custom_emoji_of, emoji_url, member_avatar_url, people_of, sticker_suffix, sticker_url
from .channel_index import MESSAGE_CHANNEL_TYPES
from .discord import snowflake_at
from .store import message_version

IMAGE_SIZE = "?size=128"


def media_of(message, guild_id=None):
    for attachment in message.get("attachments", []):
        yield "attachments", attachment["url"], ".bin"
    for embed in message.get("embeds", []):
        for kind in ("image", "thumbnail", "video"):
            media = embed.get(kind) or {}
            url = media.get("proxy_url") or (media.get("url") if kind != "video" else None)
            if url and url.startswith("http"):
                yield "embeds", url, ".bin"
    for sticker in message.get("sticker_items", []):
        yield "message-stickers", sticker_url(sticker), sticker_suffix(sticker)
    for user, member in people_of(message):
        for url in (avatar_url(user), member_avatar_url(guild_id, user, member)):
            if url:
                yield "avatars", url + IMAGE_SIZE, ".png"
    for emoji_id, animated in custom_emoji_of(message):
        yield "message-emoji", emoji_url(emoji_id, animated) + IMAGE_SIZE, ".png"


def is_quiet_archived_thread(channel, state):
    archived = (channel.get("thread_metadata") or {}).get("archived")
    return bool(archived) and channel.get("last_message_id") == state.get("last_id")


class MessageDownloader:
    __slots__ = ('discord', 'archive', 'media', 'log', 'noticed', 'window_start', 'first_download_after')

    def __init__(self, discord, archive, media, now, recheck=timedelta(days=3), since=None, log=print):
        self.discord = discord
        self.archive = archive
        self.media = media
        self.log = log
        self.noticed = now.isoformat()
        self.window_start = snowflake_at(now - recheck)
        self.first_download_after = snowflake_at(since) if since else 0

    def download(self, channel, media_parts):
        state = self.archive.state(channel["id"])
        if channel["type"] not in MESSAGE_CHANNEL_TYPES or is_quiet_archived_thread(channel, state):
            return 0
        last_id = int(state.get("last_id", self.first_download_after))
        start = min(last_id, self.window_start) if "last_id" in state else last_id
        fetched, new, edited, recent = self.fetch_changes(channel["id"], state, last_id, start)
        already_deleted = {row["id"] for row in self.archive.deleted(channel["id"])}
        gone = sorted((key for key in recent if int(key) > self.window_start
                       and key not in fetched and key not in already_deleted), key=int)
        downloaded = self.download_media(new, channel.get("guild_id"), media_parts)
        self.archive.append_messages(channel["id"], new)
        self.archive.append_deleted(channel["id"], [{"id": key, "noticed": self.noticed} for key in gone])
        self.save_progress(channel["id"], state, last_id, fetched)
        counts = [(len(new) - edited, "new"), (edited, "edited"), (len(gone), "deleted"), (downloaded, "media")]
        if new or gone:
            self.log(f"{channel.get('name', channel['id'])}: " + ", ".join(f"{n} {label}" for n, label in counts if n))
        return len(new)

    def save_progress(self, channel_id, state, last_id, fetched):
        newest = {"last_id": str(max(last_id, *map(int, fetched)))} if fetched else {}
        recent = {key: value for key, value in fetched.items() if int(key) > self.window_start}
        self.archive.save_state(channel_id, {**state, **newest, "recent": recent})

    def fetch_changes(self, channel_id, state, last_id, start):
        recent = state.get("recent")
        stored = None
        if recent is None:
            stored = self.archive.latest_versions(channel_id)
            recent = {key: value for key, value in stored.items() if int(key) > self.window_start}
        fetched, new, edited = {}, [], 0
        for message in self.discord.messages_after(channel_id, start):
            version = message_version(message)
            fetched[message["id"]] = version
            if int(message["id"]) > last_id:
                new.append(message)
                continue
            known = recent.get(message["id"])
            if known is None:
                stored = self.archive.latest_versions(channel_id) if stored is None else stored
                known = stored.get(message["id"])
            if known != version:
                new.append(message)
                edited += known is not None
        return fetched, new, edited, recent

    def download_media(self, messages, guild_id, media_parts):
        wanted = {}
        for message in messages:
            for kind, url, suffix in media_of(message, guild_id):
                if kind in media_parts and not self.media.has(url):
                    wanted.setdefault(url, suffix)
        if not wanted:
            return 0
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda item: self.media.download(*item), wanted.items()))
        self.media.record(rows)
        return sum(row["status"] == "saved" for row in rows)
