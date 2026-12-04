import re
from dataclasses import dataclass
from datetime import timedelta

from .specs import Spec, parse_spec

DEFAULT_EVERY = "5m"
DURATION = re.compile(r"(\d+)([smhdw])")
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
TIMER_SLACK = timedelta(seconds=30)


class RuleError(ValueError):
    __slots__ = ()


def parse_duration(text):
    match = DURATION.fullmatch(text.strip())
    if not match:
        raise RuleError(f"{text!r} is not a duration like 90s, 5m, 2h, 3d or 1w")
    return timedelta(seconds=int(match[1]) * UNIT_SECONDS[match[2]])


@dataclass(frozen=True, slots=True)
class Rule:
    spec: Spec
    parts: str = ""
    every: str = DEFAULT_EVERY

    def __str__(self):
        return str(self.spec) if self.spec.excluded else " ".join(filter(None, [str(self.spec), self.parts, self.every]))

    @property
    def last_run_key(self):
        return " ".join(filter(None, [str(self.spec), self.parts]))


def is_rule_line(line):
    return bool(line.strip()) and not line.lstrip().startswith("#")


def parse_rule(line):
    spec_text, *rest = line.split()
    spec = parse_spec(spec_text)
    every = [token for token in rest if DURATION.fullmatch(token)]
    parts = [token for token in rest if not DURATION.fullmatch(token)]
    if spec.excluded and rest:
        raise RuleError(f"{line.strip()}: an exclusion takes no parts and no interval")
    if len(every) > 1 or len(parts) > 1:
        raise RuleError(f"{line.strip()}: a rule is: spec [parts] [interval]")
    return Rule(spec, parts[0] if parts else "", every[0] if every else DEFAULT_EVERY)


def parse_rules(lines):
    return [parse_rule(line) for line in lines if is_rule_line(line)]


def lines_without_spec(lines, spec):
    return [line for line in lines if not (is_rule_line(line) and parse_rule(line).spec == spec)]


def lines_with_rule(lines, rule):
    return [*lines_without_spec(lines, rule.spec), str(rule)]


def exclusions_after(rules, index):
    return [rule.spec for rule in rules[index + 1:] if rule.spec.excluded]


def is_due(rule, last_run, now):
    return last_run is None or now - last_run + TIMER_SLACK >= parse_duration(rule.every)


def due_rules(rules, last_runs, now):
    return [(rule, exclusions_after(rules, index)) for index, rule in enumerate(rules)
            if not rule.spec.excluded and is_due(rule, last_runs.get(rule.last_run_key), now)]
