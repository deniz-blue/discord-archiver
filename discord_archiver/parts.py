from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ServerPart:
    file_name: str
    api_path: str


SERVER_PARTS = {
    "channels": ServerPart("channels", "/channels"), "roles": ServerPart("roles", "/roles"),
    "emoji": ServerPart("emojis", "/emojis"), "stickers": ServerPart("stickers", "/stickers"),
    "automod": ServerPart("automod", "/auto-moderation/rules"), "onboarding": ServerPart("onboarding", "/onboarding"),
    "verification": ServerPart("verification", "/member-verification"),
    "welcome-screen": ServerPart("welcome-screen", "/welcome-screen"),
    "events": ServerPart("scheduled-events", "/scheduled-events"),
}
MEDIA_PARTS = ("attachments", "embeds", "avatars", "message-emoji", "message-stickers")
PART_GROUPS = {"guild": tuple(SERVER_PARTS), "media": MEDIA_PARTS}
NODE_KINDS_OF_PART = {
    **{name: {"server"} for name in SERVER_PARTS},
    **{name: {"channel", "thread", "dm"} for name in ("messages", *MEDIA_PARTS)},
    "members": {"thread"},
}


class PartsError(ValueError):
    __slots__ = ()


def expand_part(name):
    if name in PART_GROUPS:
        return PART_GROUPS[name]
    if name in NODE_KINDS_OF_PART:
        return (name,)
    names = ", ".join([*NODE_KINDS_OF_PART, *PART_GROUPS])
    raise PartsError(f"no part called {name!r}; parts are {names}")


def fits(name, node_kinds):
    return any(NODE_KINDS_OF_PART[part] & set(node_kinds) for part in expand_part(name))


def part_names(text):
    return [name.strip() for name in (text or "").lower().split(",") if name.strip()]


def parse_parts(text, spec):
    kinds = spec.node_kinds()
    names = part_names(text)
    if not names:
        return frozenset(name for name, fitting in NODE_KINDS_OF_PART.items() if fitting & set(kinds))
    misfit = [name for name in names if not fits(name, kinds)]
    if misfit:
        raise PartsError(f"{misfit[0]} fits nothing {spec} selects ({', '.join(kinds)})")
    parts = frozenset(part for name in names for part in expand_part(name))
    if parts & set(MEDIA_PARTS) and "messages" not in parts:
        raise PartsError("media parts come from messages, so they need messages too")
    return parts
