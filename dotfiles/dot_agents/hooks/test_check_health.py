import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("check_health", os.path.join(HERE, "check-health.py"))
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)


class CheckHealth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "sessions")
        os.makedirs(os.path.join(self.root, "chat-1"))
        os.environ["CHECK_RUNS"] = os.path.join(self.tmp.name, "runs.jsonl")
        now = health.iso(health.time.time()).replace(" ", "T")
        self.now = now
        events = [
            {"type": "tool.execution_start", "timestamp": "2999-01-01T00:00:00Z", "data": {"toolName": "ask_user", "toolCallId": "c1"}},
            {"type": "hook.start", "timestamp": "2999-01-01T00:00:00Z", "data": {"hookType": "agentStop", "input": {"sessionId": "chat-1"}}},
            {"type": "hook.start", "timestamp": "2999-01-01T00:00:00Z", "data": {"hookType": "agentStop", "input": {"agentId": "w"}}},
        ]
        with open(os.path.join(self.root, "chat-1", "events.jsonl"), "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))

    def tearDown(self):
        os.environ.pop("CHECK_RUNS")

    def main(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return health.main(["--sessions", self.root])

    def runs(self, *rows):
        with open(os.environ["CHECK_RUNS"], "w") as f:
            f.write("".join(json.dumps({"time": self.now, **r}) + "\n" for r in rows))

    def test_a_check_with_triggers_and_no_runs_is_quiet(self):
        self.runs({"check": "plain-questions", "outcome": "pass"})
        self.assertEqual(self.main(), 1)
        found, _ = health.triggers(self.root, 0)
        lines, quiet = health.report(health.check_runs.rows(), found, 0)
        self.assertTrue(quiet)
        self.assertIn("QUIET question-rules: 1 question events in the chat logs, no recorded run", lines)
        self.assertIn("QUIET reply-rules: 1 stop events in the chat logs, no recorded run", lines)

    def test_every_check_ran_and_its_failures_are_counted(self):
        self.runs({"check": "plain-questions", "outcome": "pass"}, {"check": "question-rules", "outcome": "error"},
                  {"check": "reply-rules", "outcome": "unfixed", "rules": ["task_end_close", "bare_ids"]})
        self.assertEqual(self.main(), 0)
        lines, _ = health.report(health.check_runs.rows(), health.triggers(self.root, 0)[0], 0)
        self.assertIn("CHECK question-rules: 1 error", lines)
        self.assertIn("CHECK reply-rules: 1 unfixed", lines)
        self.assertIn("reply rules broken (blocked or logged): task_end_close 1, bare_ids 1", lines)


if __name__ == "__main__":
    unittest.main()
