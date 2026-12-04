from discord_archiver.discord import DiscordError

GUILD = "100"
OTHER_GUILD = "200"
THREAD_KINDS = (10, 11, 12)


class FakeDiscord:
    __slots__ = ('channels', 'messages', 'archived', 'calls', 'server_parts')

    def __init__(self):
        self.channels, self.messages, self.archived, self.calls = {}, {}, set(), []
        self.server_parts = {"roles": [{"id": "5", "name": "Mods"}], "emojis": [], "channels": []}

    def add_channel(self, channel_id, kind=0, parent_id=None, name=None, guild_id=GUILD):
        self.channels[channel_id] = {"id": channel_id, "type": kind, "guild_id": guild_id, "parent_id": parent_id,
                                     "name": name or f"channel-{channel_id}", "last_message_id": None}
        self.messages[channel_id] = []

    def add_dm(self, channel_id, recipient_id):
        self.channels[channel_id] = {"id": channel_id, "type": 1, "recipients": [{"id": recipient_id}],
                                     "last_message_id": None}
        self.messages[channel_id] = []

    def post(self, channel_id, *messages):
        self.messages[channel_id] += messages
        self.channels[channel_id]["last_message_id"] = max((m["id"] for m in self.messages[channel_id]), key=int)

    def channel(self, channel_id):
        channel = dict(self.channels[channel_id])
        if channel["type"] in THREAD_KINDS:
            channel["thread_metadata"] = {"archived": channel_id in self.archived}
        return channel

    def guild_get(self, guild_id, rest):
        if not rest:
            return {"id": guild_id, "name": f"server-{guild_id}", "approximate_member_count": len(self.calls)}
        if rest == ["channels"]:
            return [self.channel(key) for key, channel in self.channels.items()
                    if channel.get("guild_id") == guild_id and channel["type"] not in THREAD_KINDS]
        if rest == ["threads", "active"]:
            return {"threads": [self.channel(key) for key, channel in self.channels.items()
                                if channel["type"] in THREAD_KINDS and key not in self.archived]}
        if "/".join(rest) in self.server_parts:
            return self.server_parts["/".join(rest)]
        raise DiscordError("/".join(rest), 403, b"Missing Access")

    def get(self, path):
        self.calls.append(path)
        parts = path.split("?")[0].strip("/").split("/")
        if parts[0] == "channels" and parts[1] in self.channels:
            return self.channel(parts[1])
        if parts[0] == "guilds" and parts[1] in (GUILD, OTHER_GUILD):
            return self.guild_get(parts[1], parts[2:])
        if parts == ["users", "@me"]:
            return {"id": "900"}
        if parts == ["users", "@me", "channels"]:
            return [self.channel(key) for key, channel in self.channels.items() if not channel.get("guild_id")]
        raise DiscordError(path, 404, b"")

    def messages_after(self, channel_id, after):
        self.calls.append(f"messages {channel_id} after {after}")
        yield from sorted((m for m in self.messages[channel_id] if int(m["id"]) > int(after)), key=lambda m: int(m["id"]))

    def archived_threads(self, channel_id, kind, all_pages):
        if kind == "private":
            raise DiscordError("private", 403, b"")
        return [self.channel(key) for key in self.archived if self.channels[key]["parent_id"] == channel_id]

    def thread_members(self, thread_id):
        return [{"user_id": "7"}]
