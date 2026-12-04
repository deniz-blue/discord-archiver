import unittest

from discord_archiver.parts import MEDIA_PARTS, SERVER_PARTS, PartsError, parse_parts
from discord_archiver.spec_resolution import resolve_spec
from discord_archiver.specs import Spec, SpecError, parse_spec
from fake_discord import GUILD, OTHER_GUILD, FakeDiscord


class SpecParsingTest(unittest.TestCase):
    __slots__ = ()

    def test_bare_paths(self):
        for text, segments in (("456", ("456",)), ("456/123", ("456", "123")), ("456/123/*", ("456", "123", "*")),
                               ("456/*", ("456", "*")), ("456/*/*", ("456", "*", "*")), ("@me/50", ("@me", "50")),
                               (" 456/123/ ", ("456", "123"))):
            self.assertEqual(parse_spec(text), Spec(segments), text)

    def test_exclusions(self):
        self.assertEqual(parse_spec("!456/999"), Spec(("456", "999"), excluded=True))
        self.assertEqual(str(parse_spec("!456/999")), "!456/999")

    def test_every_link_form(self):
        for link in ("https://discord.com/channels/456/123", "https://ptb.discord.com/channels/456/123",
                     "https://canary.discord.com/channels/456/123", "https://discordapp.com/channels/456/123",
                     "http://discord.com/channels/456/123/", "discord.com/channels/456/123",
                     "https://discord.com/channels/456/123?foo=1", "https://canary.discordapp.com/channels/456/123/789"):
            self.assertEqual(parse_spec(link), Spec(("456", "123")), link)
        self.assertEqual(parse_spec("https://discord.com/channels/@me/50/789"), Spec(("@me", "50")))
        self.assertEqual(parse_spec("!https://discord.com/channels/456/999"), Spec(("456", "999"), excluded=True))

    def test_malformed_specs(self):
        for text in ("", "*", "*/1", "456/abc", "@me", "@me/1/2", "1/2/3/4", "https://example.com/channels/1/2"):
            with self.assertRaises(SpecError, msg=text):
                parse_spec(text)

    def test_an_exclusion_covers_its_node_and_what_is_under_it(self):
        exclusion = parse_spec("!456/999")
        self.assertTrue(exclusion.covers(("456", "999")))
        self.assertTrue(exclusion.covers(("456", "999", "5")))
        self.assertFalse(exclusion.covers(("456",)))
        self.assertFalse(exclusion.covers(("456", "998")))
        self.assertTrue(parse_spec("!456/*/*").covers(("456", "1", "2")))
        self.assertFalse(parse_spec("!456/*/*").covers(("456", "1")))


class SpecResolutionTest(unittest.TestCase):
    __slots__ = ('discord',)

    def setUp(self):
        self.discord = FakeDiscord()
        self.discord.add_channel("1")
        self.discord.add_channel("2", kind=11, parent_id="1")
        self.discord.add_channel("3", guild_id=OTHER_GUILD)
        self.discord.add_dm("50", "12")

    def resolved(self, text):
        return str(resolve_spec(self.discord, parse_spec(text)))

    def test_ids_resolve_to_what_they_are(self):
        self.assertEqual(self.resolved(GUILD), GUILD)
        self.assertEqual(self.resolved("1"), f"{GUILD}/1")
        self.assertEqual(self.resolved("2"), f"{GUILD}/1/2")
        self.assertEqual(self.resolved("50"), "@me/50")
        self.assertEqual(self.resolved("!2"), f"!{GUILD}/1/2")

    def test_thread_and_message_links_resolve_to_full_paths(self):
        self.assertEqual(self.resolved(f"https://discord.com/channels/{GUILD}/2"), f"{GUILD}/1/2")
        self.assertEqual(self.resolved(f"https://discord.com/channels/{GUILD}/2/777"), f"{GUILD}/1/2")
        self.assertEqual(self.resolved(f"https://discord.com/channels/{GUILD}/1/777"), f"{GUILD}/1")
        self.assertEqual(self.resolved("https://discord.com/channels/@me/50/777"), "@me/50")

    def test_wildcards_stay(self):
        self.assertEqual(self.resolved(f"{GUILD}/*/*"), f"{GUILD}/*/*")
        self.assertEqual(self.resolved(f"{GUILD}/1/*"), f"{GUILD}/1/*")
        self.assertEqual(self.resolved(f"{GUILD}/*/2"), f"{GUILD}/1/2")
        self.assertEqual(self.resolved("@me/*"), "@me/*")

    def test_wrong_places_and_unknown_ids_are_errors(self):
        for text in (f"{GUILD}/3", f"{OTHER_GUILD}/1/2", f"{GUILD}/2/*", "@me/1", f"{GUILD}/1/50", "4242",
                     f"{GUILD}/4242", "300/*"):
            with self.assertRaises(SpecError, msg=text):
                self.resolved(text)


class PartsTest(unittest.TestCase):
    __slots__ = ()

    def test_the_example_from_the_design(self):
        parts = parse_parts("messages,media,guild", parse_spec("456/123"))
        self.assertEqual(parts, {"messages", *MEDIA_PARTS, *SERVER_PARTS})

    def test_no_parts_means_every_part_that_fits(self):
        self.assertEqual(parse_parts("", parse_spec("456")), set(SERVER_PARTS))
        self.assertEqual(parse_parts("", parse_spec("456/123")), {"messages", *MEDIA_PARTS, *SERVER_PARTS})
        self.assertEqual(parse_parts("", parse_spec("456/123/*")), {"messages", "members", *MEDIA_PARTS, *SERVER_PARTS})
        self.assertEqual(parse_parts("", parse_spec("@me/50")), {"messages", *MEDIA_PARTS})

    def test_a_part_that_fits_no_selected_node_is_an_error(self):
        for parts, spec in (("messages", "456"), ("media", "456"), ("members", "456/123"), ("roles", "@me/50"),
                            ("guild", "@me/50"), ("nonsense", "456/*/*"), ("attachments", "456/123")):
            with self.assertRaises(PartsError, msg=f"{spec} {parts}"):
                parse_parts(parts, parse_spec(spec))

    def test_parts_are_case_and_space_tolerant(self):
        self.assertEqual(parse_parts(" Messages , roles", parse_spec("456/123")), {"messages", "roles"})


if __name__ == "__main__":
    unittest.main()
