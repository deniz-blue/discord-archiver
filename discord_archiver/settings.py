import json

from .discord import DiscordError
from .parts import SERVER_PARTS
from .store import write_json

SNAPSHOT_VOLATILE_KEYS = {"approximate_member_count", "approximate_presence_count", "last_message_id",
                          "last_pin_timestamp", "message_count", "total_message_sent", "member_count"}


def without_volatile(value):
    if isinstance(value, dict):
        return {key: without_volatile(item) for key, item in value.items() if key not in SNAPSHOT_VOLATILE_KEYS}
    if isinstance(value, list):
        return [without_volatile(item) for item in value]
    return value


def fetch_part(discord, server_id, api_path):
    try:
        return ".json", discord.get(f"/guilds/{server_id}{api_path}")
    except DiscordError as error:
        return ".error", str(error)


def differs_from_saved(saved_file, suffix, value):
    if saved_file is None or saved_file.suffix != suffix:
        return True
    if suffix == ".error":
        return saved_file.read_text().strip() != value.strip()
    return without_volatile(json.loads(saved_file.read_text())) != without_volatile(value)


def snapshot_server(discord, archive, server, parts, moment):
    fetched = {"guild": (".json", server), **{
        SERVER_PARTS[part].file_name: fetch_part(discord, server["id"], SERVER_PARTS[part].api_path)
        for part in sorted(parts & SERVER_PARTS.keys())}}
    if not any(differs_from_saved(archive.latest_settings_file(server["id"], name), *entry)
               for name, entry in fetched.items()):
        return None
    folder = archive.settings_dir(server["id"]) / moment.astimezone().strftime("%Y-%m-%d-%H%M")
    folder.mkdir(parents=True, exist_ok=True)
    for name, (suffix, value) in fetched.items():
        if suffix == ".json":
            write_json(folder / f"{name}.json", value)
        else:
            (folder / f"{name}.error").write_text(value + "\n")
    return folder
