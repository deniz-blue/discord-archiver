import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from discord_archiver.discord import snowflake_at
from discord_archiver.downloads import Downloader
from discord_archiver.parts import parse_parts
from discord_archiver.spec_resolution import resolve_spec
from discord_archiver.specs import parse_spec
from discord_archiver.store import Archive, MediaStore, url_key
from fake_discord import GUILD, FakeDiscord

NOW = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)


def message_id(days_ago, number=0):
    return str(snowflake_at(NOW - timedelta(days=days_ago)) + number)


def message(days_ago, content, number=0, edited=None, attachments=()):
    return {"id": message_id(days_ago, number), "content": content, "edited_timestamp": edited, "pinned": False,
            "flags": 0, "author": {"username": "someone"}, "embeds": [],
            "attachments": [{"id": f"a{index}", "url": url} for index, url in enumerate(attachments)]}


class ArchiverTest(unittest.TestCase):
    __slots__ = ('folder', 'root', 'archive', 'media', 'downloads')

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

    def download(self, spec_text, parts_text="", days_later=0, since=None, exclusions=()):
        spec = resolve_spec(self.discord, parse_spec(spec_text))
        Downloader(self.discord, self.archive, self.media, NOW + timedelta(days=days_later), timedelta(days=3), since,
                   log=lambda line: None).download(spec, parse_parts(parts_text, spec), exclusions)

    def test_first_download_saves_every_message_and_its_media(self):
        self.discord.add_channel("1")
        self.discord.post("1", message(30, "old"), message(1, "with a file", attachments=["https://cdn/x.png?ex=1"]))
        self.download("1")
        self.assertEqual([m["content"] for m in self.archive.messages("1")], ["old", "with a file"])
        self.assertEqual(self.archive.state("1")["last_id"], message_id(1))
        self.assertTrue(self.media.has("https://cdn/x.png?ex=2"))
        self.assertTrue(self.media.file_of("https://cdn/x.png").is_file())

    def test_later_download_records_new_edited_and_deleted_messages_once(self):
        self.discord.add_channel("1")
        kept, edited, removed = message(2, "kept"), message(2, "typo", 1), message(2, "oops", 2)
        self.discord.post("1", message(30, "old"), kept, edited, removed)
        self.download("1")

        self.discord.messages["1"] = [m for m in self.discord.messages["1"] if m is not removed]
        self.discord.messages["1"][2] = dict(edited, content="fixed", edited_timestamp="2026-11-12T11:00:00+00:00")
        self.discord.post("1", message(0, "new"))
        self.download("1")
        self.download("1")

        self.assertEqual([m["content"] for m in self.archive.messages("1")],
                         ["old", "kept", "typo", "oops", "fixed", "new"])
        self.assertEqual([row["id"] for row in self.archive.deleted("1")], [removed["id"]])

    def test_deletions_older_than_the_recheck_window_go_unnoticed(self):
        self.discord.add_channel("1")
        self.discord.post("1", message(10, "old"), message(1, "recent"))
        self.download("1")
        self.discord.messages["1"].pop(0)
        self.download("1")
        self.assertEqual(self.archive.deleted("1"), [])

    def test_threads_under_a_channel_are_downloaded_and_quiet_archived_ones_skipped(self):
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.add_channel("3", kind=11, parent_id="1")
        self.discord.post("2", message(1, "active thread"))
        self.discord.post("3", message(5, "archived thread"))
        self.discord.archived = {"3"}
        self.download(f"{GUILD}/*/*")
        self.assertEqual(len(self.archive.messages("2")), 1)
        self.assertEqual(len(self.archive.messages("3")), 1)
        self.assertTrue((self.archive.channel_dir("3") / "members.json").exists())

        self.discord.calls.clear()
        self.download(f"{GUILD}/*/*")
        self.assertTrue(any(call.startswith("messages 2 ") for call in self.discord.calls))
        self.assertFalse(any(call.startswith("messages 3 ") for call in self.discord.calls))

    def test_avatars_and_custom_emoji_are_saved_once(self):
        self.discord.add_channel("1")
        author = {"id": "7", "username": "kit", "avatar": "a_77"}
        first = dict(message(2, "hi <:blob:42>"), author=author, member={"avatar": "88"},
                     reactions=[{"emoji": {"id": "43", "name": "dance", "animated": True}, "count": 2},
                                {"emoji": {"id": None, "name": "👍"}, "count": 1}])
        plain = dict(message(2, "<a:dance:43>", 1), author={"id": str(5 << 22), "username": "new", "avatar": None})
        self.discord.post("1", first, plain)
        self.download("1")
        self.discord.post("1", dict(message(0, "again <:blob:42>"), author=author, member={"avatar": "88"}))
        self.download("1")

        cdn = "https://cdn.discordapp.com"
        self.assertCountEqual([url_key(url) for url in self.downloads], [
            f"{cdn}/avatars/7/a_77.gif", f"{cdn}/guilds/{GUILD}/users/7/avatars/88.png",
            f"{cdn}/emojis/42.webp", f"{cdn}/emojis/43.gif", f"{cdn}/embed/avatars/5.png"])
        self.assertTrue(self.media.file_of(f"{cdn}/emojis/42.webp").is_file())

    def test_a_dm_is_kept_under_both_user_ids_in_order(self):
        self.discord.add_dm("50", "12")
        self.discord.post("50", message(1, "hi"))
        self.download("50")
        self.discord.post("50", message(0, "again"))
        self.download("50")
        self.assertEqual(self.archive.channel_dir("50"), self.root / "dms" / "12-900")
        self.assertEqual([m["content"] for m in self.archive.messages("50")], ["hi", "again"])

    def snapshot_folders(self):
        return sorted(path.name for path in self.archive.settings_dir(GUILD).iterdir())

    def test_a_channel_spec_leaves_its_threads_alone_until_asked(self):
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.post("1", message(1, "in the channel"))
        self.discord.post("2", message(1, "in the thread"))
        self.download(f"{GUILD}/1")
        self.assertEqual(len(self.archive.messages("1")), 1)
        self.assertIsNone(self.archive.channel("2"))
        self.download(f"{GUILD}/1/*")
        self.assertEqual(len(self.archive.messages("2")), 1)

    def test_an_exclusion_drops_a_channel_and_its_threads_but_keeps_the_server(self):
        self.discord.add_channel("1")
        self.discord.add_channel("9")
        self.discord.add_channel("10", kind=11, parent_id="9")
        for channel_id in ("1", "9", "10"):
            self.discord.post(channel_id, message(1, "hi"))
        self.download(f"{GUILD}/*/*", exclusions=[parse_spec(f"!{GUILD}/9")])
        self.assertEqual(len(self.archive.messages("1")), 1)
        self.assertIsNone(self.archive.channel("9"))
        self.assertIsNone(self.archive.channel("10"))
        self.assertEqual(self.archive.latest_settings(GUILD, "guild")["id"], GUILD)

    def test_server_settings_get_a_new_snapshot_only_when_they_change(self):
        self.download(GUILD, "guild")
        self.download(GUILD, "guild", days_later=1)
        self.assertEqual(len(self.snapshot_folders()), 1)
        folder = self.archive.settings_dir(GUILD) / self.snapshot_folders()[0]
        self.assertTrue((folder / "emojis.json").is_file())
        self.assertTrue((folder / "scheduled-events.error").is_file())
        self.discord.server_parts["roles"] = [{"id": "5", "name": "Moderators"}]
        self.download(GUILD, "roles", days_later=2)
        self.assertEqual(len(self.snapshot_folders()), 2)
        self.assertEqual(self.archive.latest_settings(GUILD, "roles"), [{"id": "5", "name": "Moderators"}])

    def test_the_server_object_is_saved_without_any_server_part(self):
        self.discord.add_channel("1")
        self.download(f"{GUILD}/1", "messages")
        files = [path.name for path in self.archive.settings_dir(GUILD).glob("*/*")]
        self.assertEqual(files, ["guild.json"])

    def test_only_the_chosen_media_parts_are_downloaded(self):
        self.discord.add_channel("1")
        author = {"id": "7", "username": "kit", "avatar": "77"}
        self.discord.post("1", dict(message(1, "<:blob:42>", attachments=["https://cdn/x.png"]), author=author))
        self.download("1", "messages,attachments")
        self.assertEqual(self.downloads, ["https://cdn/x.png"])

    def test_since_sets_where_a_first_download_starts(self):
        self.discord.add_channel("1")
        self.discord.post("1", message(30, "old"), message(2, "older than since"), message(1, "newer"))
        self.download("1", since=NOW - timedelta(days=1, hours=12))
        self.assertEqual([m["content"] for m in self.archive.messages("1")], ["newer"])

    def test_a_thread_spec_saves_the_server_the_channel_and_the_thread(self):
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.add_channel("3", kind=11, parent_id="1")
        self.discord.post("1", message(1, "channel"))
        self.discord.post("2", message(1, "thread"))
        self.discord.post("3", message(1, "other thread"))
        self.download(f"https://discord.com/channels/{GUILD}/2")
        self.assertEqual(len(self.archive.messages("1")), 1)
        self.assertEqual(len(self.archive.messages("2")), 1)
        self.assertIsNone(self.archive.channel("3"))


if __name__ == "__main__":
    unittest.main()
