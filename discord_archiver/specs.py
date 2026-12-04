import re
from dataclasses import dataclass

ANY = "*"
DMS = "@me"
NODE_KINDS_BY_DEPTH = ("server", "channel", "thread")
DISCORD_LINK = re.compile(r"(?:https?://)?(?:(?:ptb|canary)\.)?discord(?:app)?\.com/channels/([^?#\s]+)(?:[?#]\S*)?")


class SpecError(ValueError):
    __slots__ = ()


@dataclass(frozen=True, slots=True)
class Spec:
    segments: tuple[str, ...]
    excluded: bool = False

    def __str__(self):
        return ("!" if self.excluded else "") + "/".join(self.segments)

    def is_dm(self):
        return self.segments[0] == DMS

    def node_kinds(self):
        return ("dm",) if self.is_dm() else NODE_KINDS_BY_DEPTH[:len(self.segments)]

    def covers(self, path):
        return len(self.segments) <= len(path) and all(
            segment in (ANY, part) for segment, part in zip(self.segments, path))


def is_id(segment):
    return segment.isascii() and segment.isdigit()


def check_segments(segments, text):
    if not 1 <= len(segments) <= 3:
        raise SpecError(f"{text}: a spec is server/channel/thread or @me/channel")
    first, *rest = segments
    if not (is_id(first) or first == DMS):
        raise SpecError(f"{text}: starts with a server id or @me")
    if first == DMS and len(segments) != 2:
        raise SpecError(f"{text}: a DM is @me/<channel id> or @me/*")
    wrong = [segment for segment in rest if not (is_id(segment) or segment == ANY)]
    if wrong:
        raise SpecError(f"{text}: {wrong[0]!r} is neither an id nor *")


def parse_spec(text):
    body = text.strip()
    excluded = body.startswith("!")
    body = body.removeprefix("!").strip()
    link = DISCORD_LINK.fullmatch(body)
    segments = tuple(segment for segment in (link[1] if link else body).split("/") if segment)
    if link and len(segments) == 3:
        segments = segments[:2]
    check_segments(segments, text)
    return Spec(segments, excluded)
