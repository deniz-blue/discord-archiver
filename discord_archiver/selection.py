from dataclasses import dataclass

from .channel_index import THREAD_PARENT_TYPES
from .discord import DiscordError
from .specs import ANY


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    path: tuple[str, ...]
    data: dict


def not_excluded(nodes, exclusions):
    return (node for node in nodes if not any(exclusion.covers(node.path) for exclusion in exclusions))


def by_id(channels):
    return sorted(channels, key=lambda channel: int(channel["id"]))


class NodeSelector:
    __slots__ = ('discord', 'archive', 'active_threads')

    def __init__(self, discord, archive):
        self.discord = discord
        self.archive = archive
        self.active_threads = {}

    def select(self, spec, exclusions=()):
        nodes = self.dms(spec.segments[1]) if spec.is_dm() else self.server_nodes(spec, exclusions)
        return not_excluded(nodes, exclusions)

    def server_nodes(self, spec, exclusions):
        server_id, *below = spec.segments
        yield Node("server", (server_id,), self.discord.get(f"/guilds/{server_id}?with_counts=true"))
        if not below:
            return
        for channel in not_excluded(self.channels(server_id, below[0]), exclusions):
            yield channel
            if len(below) == 2 and channel.data["type"] in THREAD_PARENT_TYPES:
                yield from not_excluded(self.threads(channel, below[1]), exclusions)

    def dms(self, segment):
        found = self.discord.get("/users/@me/channels") if segment == ANY else [
            self.discord.get(f"/channels/{segment}")]
        return [Node("dm", ("@me", channel["id"]), channel) for channel in by_id(found)]

    def channels(self, server_id, segment):
        found = self.discord.get(f"/guilds/{server_id}/channels") if segment == ANY else [
            self.discord.get(f"/channels/{segment}")]
        return [Node("channel", (server_id, channel["id"]), channel) for channel in by_id(found)]

    def threads(self, channel, segment):
        if segment != ANY:
            yield Node("thread", (*channel.path, segment), self.discord.get(f"/channels/{segment}"))
            return
        for thread in self.listed_threads(channel.data):
            yield Node("thread", (*channel.path, thread["id"]), thread)
        state = self.archive.state(channel.data["id"])
        self.archive.save_state(channel.data["id"], {**state, "threads_scanned": True})

    def server_active_threads(self, server_id):
        if server_id not in self.active_threads:
            self.active_threads[server_id] = self.discord.get(f"/guilds/{server_id}/threads/active")["threads"]
        return self.active_threads[server_id]

    def listed_threads(self, channel):
        first_scan = not self.archive.state(channel["id"]).get("threads_scanned")
        threads = {thread["id"]: thread for thread in self.server_active_threads(channel["guild_id"])
                   if thread.get("parent_id") == channel["id"]}
        for kind in ("public", "private"):
            try:
                archived = list(self.discord.archived_threads(channel["id"], kind, all_pages=first_scan))
            except DiscordError as error:
                if error.status != 403:
                    raise
                archived = []
            threads = {**{thread["id"]: thread for thread in archived}, **threads}
        return by_id(threads.values())
