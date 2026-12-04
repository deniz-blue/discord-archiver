import json
import time
import urllib.error
import urllib.request

from . import __version__

API = "https://discord.com/api/v10"
AGENT = f"discord-archiver (https://github.com/deniz-blue/discord-archiver, {__version__})"
DISCORD_EPOCH_MS = 1420070400000


class DiscordError(Exception):
    __slots__ = ('status',)

    def __init__(self, path, status, body):
        super().__init__(f"{path}: discord said {status}: {body[:300]!r}")
        self.status = status


def snowflake_at(moment):
    return (int(moment.timestamp() * 1000) - DISCORD_EPOCH_MS) << 22


class Discord:
    __slots__ = ('authorization',)

    def __init__(self, authorization):
        self.authorization = authorization

    def get(self, path):
        while True:
            request = urllib.request.Request(API + path, headers={
                "Authorization": self.authorization, "User-Agent": AGENT})
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:
                    return json.loads(answer.read())
            except urllib.error.HTTPError as error:
                body = error.read()
                if error.code != 429:
                    raise DiscordError(path, error.code, body) from None
                time.sleep(json.loads(body).get("retry_after", 1) + 0.25)

    def messages_after(self, channel_id, after):
        while page := self.get(f"/channels/{channel_id}/messages?limit=100&after={after}"):
            page.sort(key=lambda message: int(message["id"]))
            yield from page
            if len(page) < 100:
                return
            after = page[-1]["id"]

    def archived_threads(self, channel_id, kind, all_pages):
        before = None
        while True:
            answer = self.get(f"/channels/{channel_id}/threads/archived/{kind}?limit=100"
                              + (f"&before={before}" if before else ""))
            yield from answer["threads"]
            if not (all_pages and answer.get("has_more") and answer["threads"]):
                return
            before = answer["threads"][-1]["thread_metadata"]["archive_timestamp"]

    def thread_members(self, thread_id):
        members, after = [], 0
        while page := self.get(f"/channels/{thread_id}/thread-members?with_member=true&limit=100&after={after}"):
            members += page
            after = page[-1]["user_id"]
        return members
