import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .discord import Discord
from .settings import snapshot_settings
from .store import Archive, MediaStore, default_root
from .sync import Syncer


def parse_arguments():
    parser = argparse.ArgumentParser(prog="discord-archiver")
    parser.add_argument("--root", type=Path, default=default_root(),
                        help="the archive folder (default $DISCORD_ARCHIVE, else %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)

    sync = commands.add_parser("sync", help="fetch new, edited and deleted messages of channels, threads or guilds")
    sync.add_argument("ids", nargs="+", metavar="ID")
    sync.add_argument("--no-media", action="store_true")
    sync.add_argument("--recheck-days", type=float, default=3,
                      help="how far back to look for edits and deletions (default %(default)s)")

    snapshot = commands.add_parser("snapshot-settings", help="save a guild's settings, roles and channels")
    snapshot.add_argument("guild_ids", nargs="+", metavar="GUILD_ID")

    return parser.parse_args()


def main():
    arguments = parse_arguments()
    root = arguments.root.expanduser()
    archive = Archive(root)
    if not os.environ.get("DISCORD_TOKEN"):
        sys.exit("discord-archiver: DISCORD_TOKEN must hold a bot token")
    discord = Discord(os.environ["DISCORD_TOKEN"])
    with archive.locked():
        if arguments.command == "snapshot-settings":
            for guild_id in arguments.guild_ids:
                print(snapshot_settings(discord, archive, guild_id, datetime.now(timezone.utc)))
        else:
            syncer = Syncer(discord, archive, MediaStore(root), arguments.recheck_days, not arguments.no_media)
            for target_id in arguments.ids:
                syncer.sync(target_id)
