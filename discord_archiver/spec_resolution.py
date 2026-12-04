from .channel_index import THREAD_TYPES
from .discord import DiscordError
from .specs import ANY, DMS, Spec, SpecError, is_id


def path_of_channel(channel):
    if not channel.get("guild_id"):
        return (DMS, channel["id"])
    if channel["type"] in THREAD_TYPES:
        return (channel["guild_id"], channel["parent_id"], channel["id"])
    return (channel["guild_id"], channel["id"])


def fetch(discord, spec, path, what):
    try:
        return discord.get(path)
    except DiscordError as error:
        if error.status in (403, 404):
            raise SpecError(f"{spec}: {what}: Discord said {error.status}") from None
        raise


def path_of_bare_id(discord, spec, object_id):
    try:
        return path_of_channel(discord.get(f"/channels/{object_id}"))
    except DiscordError as error:
        if error.status != 404:
            raise
    fetch(discord, spec, f"/guilds/{object_id}", f"{object_id} is neither a channel nor a server")
    return (object_id,)


def placed_path(spec, given, found):
    fits_above = len(given) <= len(found) and all(
        segment in (ANY, part) for segment, part in zip(given[:-1], found[:-1]))
    if not fits_above:
        raise SpecError(f"{spec}: {given[-1]} is at {'/'.join(found)}")
    return found


def resolve_spec(discord, spec):
    ids = [index for index, segment in enumerate(spec.segments) if is_id(segment)]
    if not ids:
        return spec
    deepest = ids[-1]
    given, below = spec.segments[:deepest + 1], spec.segments[deepest + 1:]
    if deepest == 0:
        if below:
            fetch(discord, spec, f"/guilds/{given[0]}", f"no server {given[0]}")
            found = given
        else:
            found = path_of_bare_id(discord, spec, given[0])
    else:
        channel = fetch(discord, spec, f"/channels/{given[-1]}", f"no channel {given[-1]}")
        found = placed_path(spec, given, path_of_channel(channel))
    resolved = Spec((*found, *below), spec.excluded)
    if len(resolved.segments) > 3 or (found[0] == DMS and below):
        raise SpecError(f"{spec}: {'/'.join(found)} has nothing under it")
    return resolved
