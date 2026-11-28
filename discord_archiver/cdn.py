import re

CDN = "https://cdn.discordapp.com"
STICKERS = "https://media.discordapp.net/stickers"
IMAGE_PATH = re.compile(r"(avatars/\d+/(a_)?[0-9a-f]+\.(png|gif)|embed/avatars/[0-5]\.png|emojis/\d+\.(webp|gif)"
                        r"|stickers/\d+\.(png|gif))")
CUSTOM_EMOJI = re.compile(r"<(a?):\w+:(\d+)>")
STICKER_SUFFIXES = {1: ".png", 2: ".png", 3: ".json", 4: ".gif"}


def image_suffix(image_hash):
    return ".gif" if image_hash.startswith("a_") else ".png"


def default_avatar_index(user):
    discriminator = user.get("discriminator") or "0"
    return int(discriminator) % 5 if discriminator != "0" else (int(user["id"]) >> 22) % 6


def avatar_url(user):
    if not str(user.get("id", "")).isdigit():
        return None
    avatar = user.get("avatar")
    if avatar:
        return f"{CDN}/avatars/{user['id']}/{avatar}{image_suffix(avatar)}"
    return f"{CDN}/embed/avatars/{default_avatar_index(user)}.png"


def member_avatar_url(guild_id, user, member):
    avatar = (member or {}).get("avatar")
    if not (avatar and guild_id and user.get("id")):
        return None
    return f"{CDN}/guilds/{guild_id}/users/{user['id']}/avatars/{avatar}{image_suffix(avatar)}"


def emoji_url(emoji_id, animated):
    return f"{CDN}/emojis/{emoji_id}{'.gif' if animated else '.webp'}"


def sticker_url(sticker):
    return f"{STICKERS}/{sticker['id']}{sticker_suffix(sticker)}"


def sticker_suffix(sticker):
    return STICKER_SUFFIXES.get(sticker.get("format_type"), ".png")


def custom_emoji_of(message):
    in_content = [(match[2], match[1] == "a") for match in CUSTOM_EMOJI.finditer(message.get("content") or "")]
    in_reactions = [(reaction["emoji"]["id"], reaction["emoji"].get("animated", False))
                    for reaction in message.get("reactions", []) if (reaction.get("emoji") or {}).get("id")]
    return in_content + in_reactions


def people_of(message):
    replied = message.get("referenced_message") or {}
    return [(user, member) for user, member in [(message.get("author"), message.get("member")),
                                                (replied.get("author"), replied.get("member"))] if user]


def source_url_of_image_path(path):
    if not IMAGE_PATH.fullmatch(path):
        return None
    return STICKERS + path.removeprefix("stickers") if path.startswith("stickers/") else f"{CDN}/{path}"
