import argparse
import contextlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .auto_commands import add_auto_commands
from .connection import connect
from .downloads import Downloader
from .parts import PartsError, parse_parts
from .rules import RuleError, parse_duration
from .renderer_files import LiveRendererFiles, LocalRendererFiles
from .server import local_server
from .site import ArchiveSite
from .spec_resolution import resolve_spec
from .specs import SpecError, parse_spec
from .store import Archive, MediaStore, default_root


def checked_duration(text):
    try:
        parse_duration(text)
    except RuleError as error:
        raise argparse.ArgumentTypeError(str(error)) from None
    return text


def local_datetime(text):
    try:
        return datetime.fromisoformat(text).astimezone()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2026-11-01 or 2026-11-01T18:00") from None


def add_download_command(commands):
    download = commands.add_parser("download", help="save what a spec selects, once")
    download.add_argument("spec", metavar="SPEC", help="server/channel/thread, @me/channel, or a Discord link")
    download.add_argument("parts", metavar="PARTS", nargs="?", default="",
                          help="comma separated parts to fetch (default: every part that fits)")
    download.add_argument("--recheck", type=checked_duration, default="3d",
                          help="how far back to look for edits and deletions (default %(default)s)")
    download.add_argument("--since", type=local_datetime,
                          help="where a channel's first download starts, like 2026-11-01")
    download.set_defaults(run=download_command)


def add_serve_command(commands):
    serve = commands.add_parser("serve", help="show the archive in a browser on this machine")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--renderer", type=Path, default=os.environ.get("DISCORD_MESSAGE_RENDERER"),
                       help="a local build of discord-message-renderer, its dist folder (default "
                            "$DISCORD_MESSAGE_RENDERER, else the live site)")
    serve.set_defaults(run=serve_command)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(prog="discord-archiver")
    parser.add_argument("--root", type=Path, default=default_root(),
                        help="the archive folder (default $DISCORD_ARCHIVE, else %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)
    add_download_command(commands)
    add_auto_commands(commands, checked_duration)
    add_serve_command(commands)
    return parser.parse_args(argv)


def download_command(arguments, root):
    discord = connect()
    spec = resolve_spec(discord, parse_spec(arguments.spec))
    if spec.excluded:
        raise SpecError(f"{spec}: download takes a spec without !")
    parts = parse_parts(arguments.parts, spec)
    archive = Archive(root)
    with archive.locked():
        Downloader(discord, archive, MediaStore(root), datetime.now(timezone.utc),
                   parse_duration(arguments.recheck), arguments.since).download(spec, parts)


def serve_command(arguments, root):
    renderer_files = LiveRendererFiles()
    if arguments.renderer:
        renderer_dir = Path(arguments.renderer).expanduser()
        if not (renderer_dir / "embed.html").is_file():
            sys.exit(f"discord-archiver: {renderer_dir} has no embed.html; pass discord-message-renderer's built dist folder")
        renderer_files = LocalRendererFiles(renderer_dir)
    server = local_server(ArchiveSite(root, renderer_files), arguments.port)
    print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
    with server, contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


def main(argv=None):
    arguments = parse_arguments(argv)
    try:
        arguments.run(arguments, arguments.root.expanduser())
    except (SpecError, PartsError, RuleError) as error:
        sys.exit(f"discord-archiver: {error}")
