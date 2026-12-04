import http.client
import json
import re
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

from discord_archiver.renderer_files import LiveRendererFiles, LocalRendererFiles
from discord_archiver.server import local_server
from discord_archiver.site import ArchiveSite
from discord_archiver.store import Archive, MediaStore, append_jsonl, write_json

NOW = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
GUILD = "100"
INPUT_SCRIPT = re.compile(r'<script type="application/json" id="renderer-input">(.*?)</script>', re.S)


def message(number, content, edited=None, attachments=()):
    return {"id": str(1000 + number), "content": content, "edited_timestamp": edited, "author": {"username": "a"},
            "embeds": [], "attachments": [{"id": f"a{number}", "url": url, "filename": "x.png"} for url in attachments]}


class ServeTest(unittest.TestCase):
    __slots__ = ('folder', 'root', 'renderer', 'archive')

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "archive"
        self.renderer = Path(self.folder.name) / "dist"
        (self.renderer / "assets").mkdir(parents=True)
        (self.renderer / "embed.html").write_text("<p>embed</p>")
        (self.renderer / "assets" / "embed.js").write_text("export {};")
        self.archive = Archive(self.root)
        self.add_channel({"id": "1", "type": 0, "guild_id": GUILD, "name": "general", "position": 1})
        self.add_channel({"id": "2", "type": 0, "guild_id": GUILD, "name": "art", "position": 0})
        self.add_channel({"id": "3", "type": 11, "guild_id": GUILD, "name": "a thread", "parent_id": "1"})
        self.add_channel({"id": "50", "type": 1, "recipients": [{"id": "12", "username": "friend"}]}, "900")
        write_json(self.archive.settings_dir(GUILD) / "2026-11-01-1200" / "guild.json", {"id": GUILD, "name": "Club"})
        write_json(self.archive.settings_dir(GUILD) / "2026-11-01-1200" / "roles.json", [{"id": "5", "name": "Mods"}])
        self.start(page_size=100)

    def start(self, page_size, renderer_files=None):
        renderer_files = renderer_files or LocalRendererFiles(self.renderer)
        self.server = local_server(ArchiveSite(self.root, renderer_files, page_size, clock=lambda: NOW), 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def add_channel(self, channel, account_id=None):
        self.archive.add_channel_version(channel, account_id)

    def get(self, path, host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port)
        connection.request("GET", path, headers={"Host": host or f"127.0.0.1:{self.port}"})
        answer = connection.getresponse()
        body = answer.read()
        connection.close()
        return answer, body

    def renderer_input(self, path):
        answer, body = self.get(path)
        self.assertEqual(answer.status, 200)
        return json.loads(INPUT_SCRIPT.search(body.decode())[1])

    def save_media(self, url, content, suffix):
        scratch = self.root / "scratch"
        scratch.write_bytes(content)
        sha, relative = MediaStore(self.root).place(scratch, suffix)
        MediaStore(self.root).record([{"url": url, "status": "saved", "sha256": sha, "file": relative}])

    def test_channel_list_puts_threads_under_their_channel_and_dms_last(self):
        answer, body = self.get("/")
        page = body.decode()
        self.assertEqual(answer.status, 200)
        labels = re.findall(r'<a href="/channels/(\d+)">([^<]+)</a>', page)
        self.assertEqual(labels, [("2", "#art"), ("1", "#general"), ("3", "a thread"), ("50", "friend")])
        self.assertLess(page.index("Club"), page.index("Direct messages"))

    def test_channel_page_shows_current_versions_oldest_first_with_deletions_noted(self):
        append_jsonl(self.archive.channel_file("1", "messages.jsonl"), [
            message(2, "second"), message(1, "typo"), message(1, "fixed", edited="2026-11-12T11:00:00+00:00")])
        append_jsonl(self.archive.channel_file("1", "deleted.jsonl"), [{"id": "1002", "noticed": NOW.isoformat()}])
        data = self.renderer_input("/channels/1")
        self.assertEqual([m["content"] for m in data["messages"]],
                         ["fixed", f"second\n-# deleted, noticed <t:{int(NOW.timestamp())}:f>"])
        self.assertEqual(data["messages"][0]["edited_timestamp"], "2026-11-12T11:00:00+00:00")
        self.assertEqual(data["context"]["roles"], {"5": {"id": "5", "name": "Mods"}})
        self.assertEqual(data["context"]["channels"]["2"], {"id": "2", "name": "art"})

    def test_archived_media_is_linked_locally_and_unarchived_media_is_left_alone(self):
        self.save_media("https://cdn/x.png", b"png bytes", ".png")
        relative = MediaStore(self.root).file_of("https://cdn/x.png").relative_to(self.root).as_posix()
        append_jsonl(self.archive.channel_file("1", "messages.jsonl"),
                     [message(1, "", attachments=["https://cdn/x.png?ex=1", "https://cdn/gone.png"])])
        urls = [a["url"] for a in self.renderer_input("/channels/1")["messages"][0]["attachments"]]
        self.assertEqual(urls, [f"http://127.0.0.1:{self.port}/{relative}", "https://cdn/gone.png"])
        answer, body = self.get(f"/{relative}")
        self.assertEqual((answer.status, answer.getheader("Content-Type"), body), (200, "image/png", b"png bytes"))

    def test_avatars_emoji_and_stickers_saved_by_sync_are_served_at_cdn_paths(self):
        self.save_media("https://cdn.discordapp.com/avatars/7/a_77.gif", b"avatar", ".gif")
        self.save_media("https://cdn.discordapp.com/emojis/42.webp", b"emoji", ".webp")
        self.save_media("https://media.discordapp.net/stickers/9.png", b"sticker", ".png")
        for path, content_type, body in [("avatars/7/a_77.gif", "image/gif", b"avatar"),
                                         ("emojis/42.webp", "image/webp", b"emoji"),
                                         ("stickers/9.png", "image/png", b"sticker")]:
            answer, served = self.get(f"/discord-images/{path}")
            self.assertEqual((answer.status, answer.getheader("Content-Type"), served), (200, content_type, body))
        for path in ["avatars/7/a_78.gif", "emojis/43.webp", "emojis/42.png", "avatars/7/../../media.jsonl",
                     "guilds/100/users/7/avatars/88.png"]:
            self.assertEqual(self.get(f"/discord-images/{path}")[0].status, 404, path)

    def test_a_channel_opens_on_its_newest_page(self):
        self.server.shutdown()
        self.server.server_close()
        self.start(page_size=2)
        append_jsonl(self.archive.channel_file("1", "messages.jsonl"), [message(n, str(n)) for n in range(5)])
        newest = self.renderer_input("/channels/1")
        self.assertEqual([m["content"] for m in newest["messages"]], ["4"])
        self.assertEqual([m["content"] for m in self.renderer_input("/channels/1?page=2")["messages"]], ["2", "3"])
        self.assertIn('href="?page=2">Older', self.get("/channels/1")[1].decode())

    def test_renderer_files_and_the_page_script_are_served_with_a_local_only_policy(self):
        for path, content_type in [("/embed.html", "text/html"), ("/assets/embed.js", "text/javascript"),
                                   ("/channel.js", "text/javascript")]:
            answer, _ = self.get(path)
            self.assertEqual((answer.status, answer.getheader("Content-Type")), (200, content_type))
            self.assertIn("default-src 'self'", answer.getheader("Content-Security-Policy"))

    def test_without_a_local_build_the_live_renderer_files_are_passed_through_once(self):
        fetched = []
        def fetch(url):
            fetched.append(url)
            return ("text/javascript", b"export {};") if url.endswith("/assets/embed.js") else None
        self.server.shutdown()
        self.server.server_close()
        self.start(page_size=100, renderer_files=LiveRendererFiles("https://renderer.example", fetch))
        for _ in range(2):
            answer, body = self.get("/assets/embed.js")
            self.assertEqual((answer.status, answer.getheader("Content-Type"), body), (200, "text/javascript", b"export {};"))
        self.assertEqual(self.get("/assets/missing.js")[0].status, 404)
        self.assertEqual(fetched, ["https://renderer.example/assets/embed.js", "https://renderer.example/assets/missing.js"])

    def test_an_unreachable_live_renderer_answers_502(self):
        def fetch(url):
            raise OSError("offline")
        self.server.shutdown()
        self.server.server_close()
        self.start(page_size=100, renderer_files=LiveRendererFiles("https://renderer.example", fetch))
        self.assertEqual(self.get("/embed.html")[0].status, 502)

    def test_unknown_channels_and_paths_outside_the_served_folders_are_not_found(self):
        for path in ["/channels/999", "/media/../media.jsonl", "/assets/../embed.html", "/assets/..",
                     "/media/ab/" + "cd" * 32 + ".png", "/state.json"]:
            self.assertEqual(self.get(path)[0].status, 404, path)

    def test_requests_naming_another_host_are_refused(self):
        self.assertEqual(self.get("/", host=f"attacker.example:{self.port}")[0].status, 403)
        self.assertEqual(self.get("/", host=f"localhost:{self.port}")[0].status, 200)


if __name__ == "__main__":
    unittest.main()
