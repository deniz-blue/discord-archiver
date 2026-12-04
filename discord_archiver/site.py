import mimetypes
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .cdn import source_url_of_image_path
from .channel_index import channel_label, channel_sections
from .html_pages import channel_list_page, channel_page
from .renderer_input import current_messages, page_count, page_of, renderer_input, requested_page, with_local_media
from .store import Archive, MediaStore

STATIC = Path(__file__).parent / "static"
CHANNEL_PATH = re.compile(r"/channels/(\d+)")
MEDIA_PATH = re.compile(r"/media/([0-9a-f]{2})/(\1[0-9a-f]{62}\.[a-z0-9]{1,6})")
IMAGE_BASE = "/discord-images/"
RENDERER_PATH = re.compile(r"embed\.html|assets/\w[\w.-]*")


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    content_type: str
    body: bytes | Path


NOT_FOUND = Response(404, "text/plain; charset=utf-8", b"not found\n")
RENDERER_UNREACHABLE = Response(502, "text/plain; charset=utf-8", b"discord-message-renderer is unreachable\n")


def html_response(markup):
    return Response(200, "text/html; charset=utf-8", markup.encode())


def file_response(path):
    if not path.is_file():
        return NOT_FOUND
    return Response(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream", path)


class ArchiveSite:
    __slots__ = ('root', 'archive', 'media', 'renderer_files', 'page_size', 'clock')

    def __init__(self, root, renderer_files, page_size=100, clock=lambda: datetime.now(timezone.utc)):
        self.root = Path(root)
        self.archive = Archive(self.root)
        self.media = MediaStore(self.root)
        self.renderer_files = renderer_files
        self.page_size = page_size
        self.clock = clock

    def respond(self, target, origin):
        parts = urlsplit(target)
        if parts.path == "/":
            return self.channel_list()
        if parts.path == "/channel.js":
            return file_response(STATIC / "channel.js")
        if match := CHANNEL_PATH.fullmatch(parts.path):
            return self.channel(match[1], parse_qs(parts.query).get("page", [""])[0], origin)
        if match := MEDIA_PATH.fullmatch(parts.path):
            return file_response(self.root / "media" / match[1] / match[2])
        if parts.path.startswith(IMAGE_BASE):
            return self.image(parts.path.removeprefix(IMAGE_BASE))
        if RENDERER_PATH.fullmatch(parts.path[1:]):
            return self.renderer_file(parts.path[1:])
        return NOT_FOUND

    def renderer_file(self, path):
        try:
            found = self.renderer_files.get(path)
        except OSError:
            return RENDERER_UNREACHABLE
        return Response(200, *found) if found else NOT_FOUND

    def channel_list(self):
        channels = self.archive.channels()
        guild_ids = {channel["guild_id"] for channel in channels if channel.get("guild_id")}
        names = {guild_id: (self.archive.latest_settings(guild_id, "guild") or {}).get("name")
                 for guild_id in guild_ids}
        return html_response(channel_list_page(channel_sections(channels, names)))

    def image(self, path):
        url = source_url_of_image_path(path)
        self.media.read_new_index_rows()
        file = self.media.file_of(url) if url else None
        return file_response(file) if file else NOT_FOUND

    def local_url_maker(self, origin):
        self.media.read_new_index_rows()
        def local_url_of(url):
            path = self.media.file_of(url)
            return f"{origin}/{path.relative_to(self.root).as_posix()}" if path else None
        return local_url_of

    def channel(self, channel_id, page_value, origin):
        channel = self.archive.channel(channel_id)
        if channel is None:
            return NOT_FOUND
        messages = current_messages(self.archive.messages(channel_id), self.archive.deleted(channel_id))
        pages = page_count(len(messages), self.page_size)
        page = requested_page(page_value, pages)
        local_url_of = self.local_url_maker(origin)
        shown = [with_local_media(message, local_url_of) for message in page_of(messages, page, self.page_size)]
        roles = self.archive.latest_settings(channel["guild_id"], "roles") if channel.get("guild_id") else None
        data = renderer_input(shown, self.archive.channels(), roles or [], self.clock())
        return html_response(channel_page(channel_label(channel), data, page, pages))
