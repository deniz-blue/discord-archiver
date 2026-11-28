import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from discord_archiver.discord import DiscordError, snowflake_at
from discord_archiver.store import Archive, MediaStore, url_key
from discord_archiver.sync import Syncer

NOW = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
GUILD = "100"


def message_id(days_ago, number=0):
    return str(snowflake_at(NOW - timedelta(days=days_ago)) + number)


def message(days_ago, content, number=0, edited=None, attachments=()):
    return {"id": message_id(days_ago, number), "content": content, "edited_timestamp": edited, "pinned": False,
            "flags": 0, "author": {"username": "someone"}, "embeds": [],
            "attachments": [{"id": f"a{index}", "url": url} for index, url in enumerate(attachments)]}


class FakeDiscord:
    def __init__(self):
        self.channels, self.messages, self.archived, self.calls = {}, {}, {}, []

    def add_channel(self, channel_id, kind=0, parent_id=None, name=None):
        self.channels[channel_id] = {"id": channel_id, "type": kind, "guild_id": GUILD, "parent_id": parent_id,
                                     "name": name or f"channel-{channel_id}", "last_message_id": None}
        self.messages[channel_id] = []

    def post(self, channel_id, *messages):
        self.messages[channel_id] += messages
        self.channels[channel_id]["last_message_id"] = max((m["id"] for m in self.messages[channel_id]), key=int)

    def get(self, path):
        self.calls.append(path)
        parts = path.split("?")[0].strip("/").split("/")
        if parts[0] == "channels" and parts[1] in self.channels:
            return dict(self.channels[parts[1]])
        if parts == ["guilds", GUILD, "channels"]:
            return [dict(channel) for channel in self.channels.values() if channel["type"] not in (10, 11, 12)]
        if parts == ["guilds", GUILD, "threads", "active"]:
            return {"threads": [dict(channel) for key, channel in self.channels.items()
                                if channel["type"] in (10, 11, 12) and key not in self.archived]}
        if parts == ["guilds", GUILD]:
            return {"id": GUILD}
        if parts == ["users", "@me"]:
            return {"id": "900"}
        raise DiscordError(path, 404, b"")

    def messages_after(self, channel_id, after):
        self.calls.append(f"messages {channel_id}")
        yield from sorted((m for m in self.messages[channel_id] if int(m["id"]) > int(after)), key=lambda m: int(m["id"]))

    def archived_threads(self, channel_id, kind, all_pages):
        if kind == "private":
            raise DiscordError("private", 403, b"")
        return [dict(self.channels[key]) for key in self.archived if self.channels[key]["parent_id"] == channel_id]

    def thread_members(self, thread_id):
        return [{"user_id": "7"}]


class ArchiverTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "archive"
        self.archive = Archive(self.root)
        self.media = MediaStore(self.root)
        self.downloads = []

        def download(url, suffix):
            self.downloads.append(url)
            scratch = self.root / "scratch" / hashlib.sha1(url.encode()).hexdigest()
            scratch.parent.mkdir(parents=True, exist_ok=True)
            scratch.write_bytes(url_key(url).encode())
            sha, relative = self.media.place(scratch, suffix)
            return {"url": url_key(url), "status": "saved", "sha256": sha, "file": relative}

        self.media.download = download
        self.discord = FakeDiscord()

    def tearDown(self):
        self.folder.cleanup()

    def sync(self, target, days_later=0):
        Syncer(self.discord, self.archive, self.media, recheck_days=3, log=lambda line: None,
               now=NOW + timedelta(days=days_later)).sync(target)

    def test_first_sync_saves_every_message_and_its_media(self):
        self.discord.add_channel("1")
        self.discord.post("1", message(30, "old"), message(1, "with a file", attachments=["https://cdn/x.png?ex=1"]))
        self.sync("1")
        self.assertEqual([m["content"] for m in self.archive.messages("1")], ["old", "with a file"])
        self.assertEqual(self.archive.state("1")["last_id"], message_id(1))
        self.assertTrue(self.media.has("https://cdn/x.png?ex=2"))
        self.assertTrue(self.media.file_of("https://cdn/x.png").is_file())

    def test_later_sync_records_new_edited_and_deleted_messages_once(self):
        self.discord.add_channel("1")
        kept, edited, removed = message(2, "kept"), message(2, "typo", 1), message(2, "oops", 2)
        self.discord.post("1", message(30, "old"), kept, edited, removed)
        self.sync("1")

        self.discord.messages["1"] = [m for m in self.discord.messages["1"] if m is not removed]
        self.discord.messages["1"][2] = dict(edited, content="fixed", edited_timestamp="2026-11-12T11:00:00+00:00")
        self.discord.post("1", message(0, "new"))
        self.sync("1")
        self.sync("1")

        self.assertEqual([m["content"] for m in self.archive.messages("1")],
                         ["old", "kept", "typo", "oops", "fixed", "new"])
        self.assertEqual([row["id"] for row in self.archive.deleted("1")], [removed["id"]])

    def test_deletions_older_than_the_recheck_window_go_unnoticed(self):
        self.discord.add_channel("1")
        self.discord.post("1", message(10, "old"), message(1, "recent"))
        self.sync("1")
        self.discord.messages["1"].pop(0)
        self.sync("1")
        self.assertEqual(self.archive.deleted("1"), [])

    def test_threads_under_a_channel_are_synced_and_quiet_archived_ones_skipped(self):
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.add_channel("3", kind=11, parent_id="1")
        self.discord.post("2", message(1, "active thread"))
        self.discord.post("3", message(5, "archived thread"))
        self.discord.archived = {"3"}
        self.sync(GUILD)
        self.assertEqual(len(self.archive.messages("2")), 1)
        self.assertEqual(len(self.archive.messages("3")), 1)
        self.assertTrue((self.archive.channel_dir("3") / "members.json").exists())

        self.discord.calls.clear()
        self.sync(GUILD)
        self.assertIn("messages 2", self.discord.calls)
        self.assertNotIn("messages 3", self.discord.calls)

    def test_avatars_and_custom_emoji_are_saved_once(self):
        self.discord.add_channel("1")
        author = {"id": "7", "username": "kit", "avatar": "a_77"}
        first = dict(message(2, "hi <:blob:42>"), author=author, member={"avatar": "88"},
                     reactions=[{"emoji": {"id": "43", "name": "dance", "animated": True}, "count": 2},
                                {"emoji": {"id": None, "name": "👍"}, "count": 1}])
        plain = dict(message(2, "<a:dance:43>", 1), author={"id": str(5 << 22), "username": "new", "avatar": None})
        self.discord.post("1", first, plain)
        self.sync("1")
        self.discord.post("1", dict(message(0, "again <:blob:42>"), author=author, member={"avatar": "88"}))
        self.sync("1")

        cdn = "https://cdn.discordapp.com"
        self.assertCountEqual([url_key(url) for url in self.downloads], [
            f"{cdn}/avatars/7/a_77.gif", f"{cdn}/guilds/{GUILD}/users/7/avatars/88.png",
            f"{cdn}/emojis/42.webp", f"{cdn}/emojis/43.gif", f"{cdn}/embed/avatars/5.png"])
        self.assertTrue(self.media.file_of(f"{cdn}/emojis/42.webp").is_file())

    def test_a_dm_is_kept_under_both_user_ids_in_order(self):
        self.discord.channels["50"] = {"id": "50", "type": 1, "recipients": [{"id": "12"}], "last_message_id": None}
        self.discord.messages["50"] = []
        self.discord.post("50", message(1, "hi"))
        self.sync("50")
        self.discord.post("50", message(0, "again"))
        self.sync("50")
        self.assertEqual(self.archive.channel_dir("50"), self.root / "dms" / "12-900")
        self.assertEqual([m["content"] for m in self.archive.messages("50")], ["hi", "again"])


if __name__ == "__main__":
    unittest.main()
