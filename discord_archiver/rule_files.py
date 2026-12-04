import json
from datetime import datetime
from pathlib import Path

from .rules import lines_with_rule, lines_without_spec, parse_rules
from .store import write_json


class RuleFiles:
    __slots__ = ('rules_path', 'last_runs_path')

    def __init__(self, root):
        self.rules_path = Path(root) / "auto-rules.txt"
        self.last_runs_path = Path(root) / "auto-last-runs.json"

    def lines(self):
        return self.rules_path.read_text().splitlines() if self.rules_path.exists() else []

    def rules(self):
        return parse_rules(self.lines())

    def write_lines(self, lines):
        self.rules_path.parent.mkdir(parents=True, exist_ok=True)
        scratch = self.rules_path.with_suffix(".txt.part")
        scratch.write_text("".join(f"{line}\n" for line in lines))
        scratch.replace(self.rules_path)

    def add(self, rule):
        self.write_lines(lines_with_rule(self.lines(), rule))

    def remove(self, spec):
        before = self.lines()
        after = lines_without_spec(before, spec)
        self.write_lines(after)
        return len(before) - len(after)

    def last_runs(self):
        if not self.last_runs_path.exists():
            return {}
        return {key: datetime.fromisoformat(value) for key, value in json.loads(self.last_runs_path.read_text()).items()}

    def record_run(self, rule, moment):
        runs = {key: value.isoformat() for key, value in self.last_runs().items()}
        write_json(self.last_runs_path, {**runs, rule.last_run_key: moment.isoformat()})
