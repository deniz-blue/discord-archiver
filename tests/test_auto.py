import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from discord_archiver.auto_commands import add_rule, install_systemd, rule_list_lines, run_due_rules
from discord_archiver.connection import connect
from discord_archiver.credentials import BOT_TOKEN_NAMES, USER_TOKEN_NAME, find_authorization, parse_dotenv
from discord_archiver.discord import snowflake_at
from discord_archiver.rule_files import RuleFiles
from discord_archiver.rules import RuleError, due_rules, lines_with_rule, parse_duration, parse_rule, parse_rules
from discord_archiver.specs import SpecError, parse_spec
from discord_archiver.store import Archive
from fake_discord import GUILD, FakeDiscord

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
TOKEN_NAMES = (*BOT_TOKEN_NAMES, USER_TOKEN_NAME)


def message(content, days_ago=1):
    return {"id": str(snowflake_at(NOW - timedelta(days=days_ago))), "content": content, "attachments": [],
            "embeds": [], "author": {"username": "someone"}}


class RulesTest(unittest.TestCase):
    __slots__ = ()

    def test_rule_lines(self):
        self.assertEqual(str(parse_rule("456/123/* messages,media 1h")), "456/123/* messages,media 1h")
        self.assertEqual(str(parse_rule("456/123")), "456/123 5m")
        self.assertEqual(parse_rule("456 2d").every, "2d")
        self.assertEqual(str(parse_rule("!456/999")), "!456/999")
        for line in ("!456/999 messages", "456 messages roles", "456 5m 1h", "nonsense"):
            with self.assertRaises((RuleError, SpecError), msg=line):
                parse_rule(line)

    def test_durations(self):
        self.assertEqual(parse_duration("90s"), timedelta(seconds=90))
        self.assertEqual(parse_duration("3d"), timedelta(days=3))
        with self.assertRaises(RuleError):
            parse_duration("5 minutes")

    def test_an_exclusion_applies_to_the_rules_above_it(self):
        rules = parse_rules(["# staff", "456/*/* messages", "!456/999", "456/999/* messages 1h", "!456/999/5"])
        due = {str(rule): [str(spec) for spec in exclusions] for rule, exclusions in due_rules(rules, {}, NOW)}
        self.assertEqual(due, {"456/*/* messages 5m": ["!456/999", "!456/999/5"],
                               "456/999/* messages 1h": ["!456/999/5"]})

    def test_adding_a_spec_again_moves_it_to_the_end_and_keeps_comments(self):
        lines = ["# keep", "456/1 messages 5m", "456/2 5m"]
        self.assertEqual(lines_with_rule(lines, parse_rule("456/1 roles 1h")), ["# keep", "456/2 5m", "456/1 roles 1h"])

    def test_due_rules(self):
        rules = parse_rules(["456/1 5m", "456/2 1h", "456/3 1h"])
        last_runs = {"456/1": NOW - timedelta(minutes=4, seconds=40), "456/2": NOW - timedelta(minutes=30)}
        self.assertEqual([str(rule.spec) for rule, _ in due_rules(rules, last_runs, NOW)], ["456/1", "456/3"])


class AutoTest(unittest.TestCase):
    __slots__ = ('folder', 'root', 'rule_files', 'discord')

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "archive"
        self.rule_files = RuleFiles(self.root)
        self.discord = FakeDiscord()
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.add_channel("9")
        for channel_id in ("1", "2", "9"):
            self.discord.post(channel_id, message(f"hi in {channel_id}"))

    def tearDown(self):
        self.folder.cleanup()

    def update(self, now=NOW):
        lines = []
        failures = run_due_rules(self.discord, self.root, now, log=lines.append)
        return failures, lines

    def test_add_resolves_the_spec_and_checks_the_parts(self):
        add_rule(self.discord, self.rule_files, f"https://discord.com/channels/{GUILD}/2", "Messages", "1h")
        add_rule(self.discord, self.rule_files, f"!{GUILD}/9", "", "5m")
        self.assertEqual(self.rule_files.lines(), [f"{GUILD}/1/2 messages 1h", f"!{GUILD}/9"])
        with self.assertRaises(SpecError):
            add_rule(self.discord, self.rule_files, f"{GUILD}/4242", "", "5m")
        self.assertEqual(len(self.rule_files.lines()), 2)

    def test_update_runs_due_rules_and_remembers_when(self):
        add_rule(self.discord, self.rule_files, f"{GUILD}/*/*", "messages", "5m")
        add_rule(self.discord, self.rule_files, f"!{GUILD}/9", "", "5m")
        failures, lines = self.update()
        self.assertEqual((failures, lines[1:]), (0, ["channel-1: 1 new", "channel-2: 1 new"]))
        self.assertTrue(lines[0].startswith("server-100: new settings snapshot "))
        self.assertEqual(Archive(self.root).channel("9"), None)
        self.assertEqual(self.update(NOW + timedelta(minutes=1)), (0, []))
        self.assertIn("(last run ", rule_list_lines(self.rule_files)[0])
        self.assertEqual(rule_list_lines(self.rule_files)[1], f"!{GUILD}/9")
        self.discord.post("1", message("again", 0))
        self.assertEqual(self.update(NOW + timedelta(minutes=5)), (0, ["channel-1: 1 new"]))

    def test_install_systemd_writes_units_and_never_a_token(self):
        config_home = Path(self.folder.name) / "config"
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config_home)}), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            install_systemd(SimpleNamespace(), self.root)
        service = (config_home / "systemd/user/discord-archiver.service").read_text()
        timer = (config_home / "systemd/user/discord-archiver.timer").read_text()
        self.assertIn(f"EnvironmentFile={config_home}/discord-archiver/env", service)
        self.assertIn(f"--root {self.root} auto update", service)
        self.assertIn("Persistent=true", timer)
        self.assertIn("OnCalendar=*:*:00", timer)
        self.assertIn("systemctl --user enable --now discord-archiver.timer", printed.getvalue())
        self.assertFalse((config_home / "discord-archiver" / "env").exists())


class CredentialsTest(unittest.TestCase):
    __slots__ = ()

    def test_dotenv_lines(self):
        text = "# comment\nexport DISCORD_TOKEN='a b'\nTOKEN=\"c\"\nBOT_TOKEN=d # note\n\nnot a pair\n"
        self.assertEqual(parse_dotenv(text), {"DISCORD_TOKEN": "a b", "TOKEN": "c", "BOT_TOKEN": "d"})

    def test_lookup_order(self):
        self.assertEqual(find_authorization({"TOKEN": "env"}, {"DISCORD_TOKEN": "file"}).header, "Bot env")
        self.assertEqual(find_authorization({}, {"TOKEN": "x", "BOT_TOKEN": "y"}).header, "Bot y")
        self.assertEqual(find_authorization({USER_TOKEN_NAME: "u"}, {"TOKEN": "b"}).header, "Bot b")
        user = find_authorization({}, {USER_TOKEN_NAME: "u"})
        self.assertEqual((user.header, user.is_user_token), ("u", True))
        self.assertIsNone(find_authorization({"OTHER": "x"}, {}))

    def test_connect_reads_dotenv_and_says_when_a_user_token_is_used(self):
        clean = {key: value for key, value in os.environ.items() if key not in TOKEN_NAMES}
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, clean, clear=True):
            (Path(folder) / ".env").write_text(f"{USER_TOKEN_NAME}=fake-user-token\n")
            with contextlib.redirect_stderr(io.StringIO()) as said:
                discord = connect(Path(folder))
            self.assertEqual(discord.authorization, "fake-user-token")
            self.assertIn("user token", said.getvalue())
            self.assertNotIn("fake-user-token", said.getvalue())
            (Path(folder) / ".env").unlink()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
                connect(Path(folder))
            self.assertTrue(all(name in str(stopped.exception.code) for name in TOKEN_NAMES))


if __name__ == "__main__":
    unittest.main()
