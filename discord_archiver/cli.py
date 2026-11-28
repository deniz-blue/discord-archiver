import argparse
import contextlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .discord import Discord
from .server import local_server
from .settings import snapshot_settings
from .site import ArchiveSite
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

    serve = commands.add_parser("serve", help="show the archive in a browser on this machine")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--renderer", type=Path, default=os.environ.get("DISCORD_MESSAGE_RENDERER"),
                       help="discord-message-renderer's built dist folder (default $DISCORD_MESSAGE_RENDERER)")

    return parser.parse_args()


def serve(root, renderer_dir, port):
    if renderer_dir is None or not (Path(renderer_dir).expanduser() / "embed.html").is_file():
        sys.exit("discord-archiver: --renderer or $DISCORD_MESSAGE_RENDERER must name discord-message-renderer's "
                 "built dist folder")
    server = local_server(ArchiveSite(root, Path(renderer_dir).expanduser()), port)
    print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
    with server, contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


def main():
    arguments = parse_arguments()
    root = arguments.root.expanduser()
    if arguments.command == "serve":
        return serve(root, arguments.renderer, arguments.port)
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
