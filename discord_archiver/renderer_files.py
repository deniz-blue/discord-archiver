import mimetypes
import urllib.error
import urllib.request
from pathlib import Path

LIVE_RENDERER = "https://discord-message-renderer.tsx.lt"
# Cloudflare answers 403 to urllib's default User-Agent.
HEADERS = {"User-Agent": "discord-archiver"}


def content_type_of(path):
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


def fetch_url(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=10) as answer:
            return answer.headers.get_content_type(), answer.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return
        raise


class LocalRendererFiles:
    __slots__ = ('folder',)

    def __init__(self, folder):
        self.folder = Path(folder)

    def get(self, path):
        file = self.folder / path
        return (content_type_of(file.name), file) if file.is_file() else None


class LiveRendererFiles:
    __slots__ = ('origin', 'fetch', 'cache')

    def __init__(self, origin=LIVE_RENDERER, fetch=fetch_url):
        self.origin = origin
        self.fetch = fetch
        self.cache = {}

    def get(self, path):
        if path not in self.cache:
            found = self.fetch(f"{self.origin}/{path}")
            if found is None:
                return
            self.cache[path] = found
        return self.cache[path]
