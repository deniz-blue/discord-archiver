import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .connection import connect
from .discord import DiscordError
from .downloads import Downloader
from .parts import PartsError, parse_parts, part_names
from .rule_files import RuleFiles
from .rules import DEFAULT_EVERY, Rule, RuleError, due_rules
from .spec_resolution import resolve_spec
from .specs import parse_spec
from .store import Archive, MediaStore
from .systemd_units import UNIT_NAME, write_units


def add_auto_commands(commands, checked_duration):
    auto = commands.add_parser("auto", help="rules for what to download on a schedule").add_subparsers(
        dest="auto_command", required=True)
    add = auto.add_parser("add", help="add a rule, or an exclusion with '!SPEC'")
    add.add_argument("spec", metavar="SPEC")
    add.add_argument("parts", metavar="PARTS", nargs="?", default="")
    add.add_argument("--every", type=checked_duration, default=DEFAULT_EVERY,
                     help="how often the rule runs (default %(default)s)")
    add.set_defaults(run=lambda arguments, root: print(
        add_rule(connect(), RuleFiles(root), arguments.spec, arguments.parts, arguments.every)))
    remove = auto.add_parser("remove", help="remove the rule for a spec")
    remove.add_argument("spec", metavar="SPEC")
    remove.set_defaults(run=lambda arguments, root: remove_rule(RuleFiles(root), arguments.spec))
    auto.add_parser("list", help="the rules and when each last ran").set_defaults(
        run=lambda arguments, root: print("\n".join(rule_list_lines(RuleFiles(root)))))
    auto.add_parser("update", help="run the rules that are due").set_defaults(
        run=lambda arguments, root: sys.exit(1 if run_due_rules(connect(), root, datetime.now(timezone.utc)) else 0))
    auto.add_parser("install-systemd", help="write a user timer that runs auto update every minute").set_defaults(
        run=install_systemd)


def add_rule(discord, rule_files, spec_text, parts_text, every):
    spec = resolve_spec(discord, parse_spec(spec_text))
    if spec.excluded and parts_text:
        raise RuleError(f"{spec}: an exclusion takes no parts")
    if not spec.excluded:
        parse_parts(parts_text, spec)
    rule = Rule(spec, ",".join(part_names(parts_text)), every)
    rule_files.add(rule)
    return rule


def remove_rule(rule_files, spec_text):
    spec = parse_spec(spec_text)
    if rule_files.remove(spec) or rule_files.remove(resolve_spec(connect(), spec)):
        return
    raise RuleError(f"no rule for {spec}")


def rule_list_lines(rule_files):
    last_runs = rule_files.last_runs()
    when = lambda rule: last_runs[rule.last_run_key].astimezone().strftime("%Y-%m-%d %H:%M") \
        if rule.last_run_key in last_runs else "never"
    return [str(rule) if rule.spec.excluded else f"{rule}  (last run {when(rule)})" for rule in rule_files.rules()]


def run_due_rules(discord, root, now, log=print):
    archive, rule_files = Archive(root), RuleFiles(root)
    failures = 0
    with archive.locked():
        downloader = Downloader(discord, archive, MediaStore(root), now, log=log)
        for rule, exclusions in due_rules(rule_files.rules(), rule_files.last_runs(), now):
            try:
                downloader.download(rule.spec, parse_parts(rule.parts, rule.spec), exclusions)
            except (DiscordError, PartsError) as error:
                print(f"discord-archiver: {rule}: {error}", file=sys.stderr)
                failures += 1
                continue
            rule_files.record_run(rule, now)
    return failures


def install_systemd(arguments, root):
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    command = [Path(sys.argv[0]).absolute(), "--root", root.absolute(), "auto", "update"]
    service, timer, environment_file = write_units(config_home, command)
    print(f"wrote {service}\nwrote {timer}\n"
          f"put DISCORD_TOKEN=<bot token> in {environment_file} (chmod 600), then:\n"
          f"  systemctl --user daemon-reload\n  systemctl --user enable --now {UNIT_NAME}.timer")
