from datetime import timedelta

from .discord import DiscordError
from .messages import MessageDownloader
from .parts import MEDIA_PARTS
from .selection import NodeSelector
from .settings import snapshot_server


class Downloader:
    __slots__ = ('discord', 'archive', 'now', 'log', 'selector', 'messages', 'account')

    def __init__(self, discord, archive, media, now, recheck=timedelta(days=3), since=None, log=print):
        self.discord = discord
        self.archive = archive
        self.now = now
        self.log = log
        self.selector = NodeSelector(discord, archive)
        self.messages = MessageDownloader(discord, archive, media, now, recheck, since, log)
        self.account = None

    def download(self, spec, parts, exclusions=()):
        for node in self.selector.select(spec, exclusions):
            if node.kind == "server":
                self.save_server(node, parts)
            else:
                self.save_channel(node, parts)

    def save_server(self, node, parts):
        folder = snapshot_server(self.discord, self.archive, node.data, parts, self.now)
        if folder:
            self.log(f"{node.data.get('name', node.data['id'])}: new settings snapshot {folder.name}")

    def save_channel(self, node, parts):
        channel = node.data
        self.archive.record_channel(channel, self.account_id() if channel["type"] == 1 else None)
        try:
            new = self.messages.download(channel, parts & set(MEDIA_PARTS)) if "messages" in parts else 0
        except DiscordError as error:
            if error.status != 403:
                raise
            return self.log(f"{channel.get('name', channel['id'])}: no access")
        if "members" in parts and node.kind == "thread" and (new or not self.archive.has_members(channel["id"])):
            self.save_members(channel["id"])

    def save_members(self, thread_id):
        try:
            self.archive.save_members(thread_id, self.discord.thread_members(thread_id))
        except DiscordError as error:
            if error.status != 403:
                raise

    def account_id(self):
        if self.account is None:
            self.account = self.discord.get("/users/@me")["id"]
        return self.account
