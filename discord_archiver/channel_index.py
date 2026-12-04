THREAD_TYPES = {10, 11, 12}
DM_TYPES = {1, 3}
MESSAGE_CHANNEL_TYPES = {0, 1, 2, 3, 5, 13} | THREAD_TYPES
THREAD_PARENT_TYPES = {0, 5, 15, 16}


def user_name(user):
    return user.get("global_name") or user.get("username") or user["id"]


def channel_label(channel):
    if channel["type"] in DM_TYPES:
        return channel.get("name") or ", ".join(map(user_name, channel.get("recipients", []))) or channel["id"]
    if channel["type"] in THREAD_TYPES:
        return channel.get("name") or channel["id"]
    return "#" + (channel.get("name") or channel["id"])


def channel_rows(channels):
    ids = {channel["id"] for channel in channels}
    is_nested = lambda channel: channel["type"] in THREAD_TYPES and channel.get("parent_id") in ids
    tops = sorted((channel for channel in channels if not is_nested(channel)),
                  key=lambda channel: (channel.get("position") or 0, channel_label(channel), int(channel["id"])))
    threads = sorted((channel for channel in channels if is_nested(channel)),
                     key=lambda channel: int(channel["id"]), reverse=True)
    return [row for top in tops
            for row in [(top, 0), *((thread, 1) for thread in threads if thread["parent_id"] == top["id"])]]


def channel_sections(channels, guild_names):
    guild_ids = sorted({channel["guild_id"] for channel in channels if channel.get("guild_id")}, key=int)
    guilds = [(guild_names.get(guild_id) or f"Server {guild_id}",
               channel_rows([channel for channel in channels if channel.get("guild_id") == guild_id]))
              for guild_id in guild_ids]
    dms = [channel for channel in channels if not channel.get("guild_id")]
    return guilds + ([("Direct messages", channel_rows(dms))] if dms else [])
