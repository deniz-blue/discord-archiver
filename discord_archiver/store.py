import fcntl
import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from .discord import AGENT

VOLATILE_CHANNEL_KEYS = {"last_message_id", "last_pin_timestamp", "message_count", "total_message_sent",
                         "member_count", "member", "position"}


def default_root():
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return Path(os.environ.get("DISCORD_ARCHIVE") or data_home / "discord-archiver")


def read_jsonl(path):
    if not path.exists():
        return []
    with open(path) as lines:
        return [json.loads(line) for line in lines if line.strip()]


def append_jsonl(path, rows):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as lines:
        for row in rows:
            lines.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(path.suffix + ".part")
    scratch.write_text(json.dumps(value, indent=2, ensure_ascii=False))
    scratch.replace(path)


def message_version(message):
    seen = [message.get("edited_timestamp"), message.get("content"), message.get("pinned"), message.get("flags"),
            [attachment["id"] for attachment in message.get("attachments", [])], len(message.get("embeds", []))]
    return hashlib.sha1(json.dumps(seen, sort_keys=True).encode()).hexdigest()[:16]


def channel_without_volatile(channel):
    return {key: value for key, value in channel.items() if key not in VOLATILE_CHANNEL_KEYS}


class Archive:
    __slots__ = ('root', 'channel_folders')

    def __init__(self, root):
        self.root = Path(root)
        self.channel_folders = {}

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def guild_dir(self, guild_id):
        return self.root / "guilds" / str(guild_id)

    def settings_dir(self, guild_id):
        return self.guild_dir(guild_id) / "settings"

    def home_of(self, channel, account_id=None):
        if channel.get("guild_id"):
            return self.guild_dir(channel["guild_id"]) / "channels" / channel["id"]
        if channel["type"] != 1:
            return self.root / "dms" / channel["id"]
        if account_id is None:
            raise ValueError(f"DM {channel['id']} needs the archiving account's id to be placed")
        people = sorted({account_id, *(user["id"] for user in channel.get("recipients", []))}, key=int)
        return self.root / "dms" / "-".join(people)

    def find_channel_folders(self):
        folders = {path.name: path for path in self.root.glob("guilds/*/channels/*")}
        for path in self.root.glob("dms/*"):
            versions = read_jsonl(path / "channel.jsonl")
            if versions:
                folders[versions[0]["id"]] = path
        return folders

    def channels(self):
        versions = (read_jsonl(folder / "channel.jsonl") for folder in self.find_channel_folders().values())
        return [rows[-1] for rows in versions if rows]

    def latest_settings(self, guild_id, part):
        snapshots = sorted(self.settings_dir(guild_id).glob(f"*/{part}.json"))
        return json.loads(snapshots[-1].read_text()) if snapshots else None

    def latest_settings_file(self, guild_id, part):
        files = [*self.settings_dir(guild_id).glob(f"*/{part}.json"), *self.settings_dir(guild_id).glob(f"*/{part}.error")]
        return max(files, key=lambda path: path.parent.name, default=None)

    def channel_dir(self, channel_id):
        channel_id = str(channel_id)
        if channel_id not in self.channel_folders:
            self.channel_folders = self.find_channel_folders()
        return self.channel_folders.get(channel_id)

    def channel_file(self, channel_id, name):
        folder = self.channel_dir(channel_id)
        if folder is None:
            raise KeyError(f"channel {channel_id} is not in the archive yet")
        return folder / name

    def read_channel_rows(self, channel_id, name):
        folder = self.channel_dir(channel_id)
        return read_jsonl(folder / name) if folder else []

    def channel_versions(self, channel_id):
        return self.read_channel_rows(channel_id, "channel.jsonl")

    def channel(self, channel_id):
        versions = self.channel_versions(channel_id)
        return versions[-1] if versions else None

    def add_channel_version(self, channel, account_id=None):
        folder = self.channel_dir(channel["id"]) or self.home_of(channel, account_id)
        append_jsonl(folder / "channel.jsonl", [channel])
        self.channel_folders[channel["id"]] = folder

    def record_channel(self, channel, account_id=None):
        latest = self.channel(channel["id"])
        if latest is None or channel_without_volatile(latest) != channel_without_volatile(channel):
            self.add_channel_version(channel, account_id)

    def state(self, channel_id):
        folder = self.channel_dir(channel_id)
        path = folder / "state.json" if folder else None
        return json.loads(path.read_text()) if path and path.exists() else {}

    def save_state(self, channel_id, state):
        write_json(self.channel_file(channel_id, "state.json"), state)

    def messages(self, channel_id):
        return self.read_channel_rows(channel_id, "messages.jsonl")

    def append_messages(self, channel_id, messages):
        if messages:
            append_jsonl(self.channel_file(channel_id, "messages.jsonl"), messages)

    def deleted(self, channel_id):
        return self.read_channel_rows(channel_id, "deleted.jsonl")

    def append_deleted(self, channel_id, rows):
        if rows:
            append_jsonl(self.channel_file(channel_id, "deleted.jsonl"), rows)

    def has_members(self, channel_id):
        folder = self.channel_dir(channel_id)
        return bool(folder) and (folder / "members.json").exists()

    def save_members(self, channel_id, members):
        write_json(self.channel_file(channel_id, "members.json"), members)

    def latest_versions(self, channel_id):
        return {message["id"]: message_version(message) for message in self.messages(channel_id)}


def url_key(url):
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def suffix_of(url, fallback):
    suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    return suffix if 1 < len(suffix) <= 6 else fallback


class MediaStore:
    __slots___ = ('root', 'index_path', 'index', 'index_read_up_to', 'index_lock')

    def __init__(self, root):
        self.root = Path(root)
        self.index_path = self.root / "media.jsonl"
        self.index = {}
        self.index_read_up_to = 0
        self.index_lock = threading.Lock()
        self.read_new_index_rows()

    def read_new_index_rows(self):
        if not self.index_path.exists():
            return
        with self.index_lock, open(self.index_path, "rb") as lines:
            lines.seek(self.index_read_up_to)
            while (line := lines.readline()).endswith(b"\n"):
                if line.strip():
                    row = json.loads(line)
                    self.index[row["url"]] = row
                self.index_read_up_to = lines.tell()

    def has(self, url):
        return self.index.get(url_key(url), {}).get("status") == "saved"

    def file_of(self, url):
        row = self.index.get(url_key(url))
        return self.root / row["file"] if row and row.get("file") else None

    def place(self, source, suffix):
        digest = hashlib.sha256()
        with open(source, "rb") as data:
            for block in iter(lambda: data.read(1 << 20), b""):
                digest.update(block)
        sha = digest.hexdigest()
        relative = Path("media") / sha[:2] / (sha + suffix)
        target = self.root / relative
        if target.exists():
            Path(source).unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            Path(source).replace(target)
        return sha, str(relative)

    def download(self, url, fallback_suffix):
        scratch_dir = self.root / "media" / "incoming"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        scratch = scratch_dir / hashlib.sha1(url.encode()).hexdigest()
        status = "failed"
        for attempt in range(4):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": AGENT})
                with urllib.request.urlopen(request, timeout=120) as answer, open(scratch, "wb") as out:
                    shutil.copyfileobj(answer, out)
                sha, relative = self.place(scratch, suffix_of(url, fallback_suffix))
                return {"url": url_key(url), "status": "saved", "sha256": sha, "file": relative}
            except urllib.error.HTTPError as error:
                status = f"http {error.code}"
                if error.code in (403, 404, 410, 415):
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            if attempt < 3:
                time.sleep(2 ** attempt)
        scratch.unlink(missing_ok=True)
        return {"url": url_key(url), "status": status}

    def record(self, rows):
        for row in rows:
            self.index[row["url"]] = row
        append_jsonl(self.index_path, rows)
