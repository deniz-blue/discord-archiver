from .discord import DiscordError
from .store import write_json

SETTINGS_PARTS = {
    "guild": "?with_counts=true", "channels": "/channels", "roles": "/roles", "automod": "/auto-moderation/rules",
    "onboarding": "/onboarding", "verification": "/member-verification", "welcome-screen": "/welcome-screen",
    "emojis": "/emojis", "stickers": "/stickers", "scheduled-events": "/scheduled-events",
    "threads-active": "/threads/active",
}


def snapshot_settings(discord, archive, guild_id, moment, log=print):
    folder = archive.settings_dir(guild_id) / moment.astimezone().strftime("%Y-%m-%d-%H%M")
    folder.mkdir(parents=True, exist_ok=True)
    for name, path in SETTINGS_PARTS.items():
        try:
            write_json(folder / f"{name}.json", discord.get(f"/guilds/{guild_id}{path}"))
        except DiscordError as error:
            (folder / f"{name}.error").write_text(str(error) + "\n")
            log(f"{name}: {error}")
    return folder

