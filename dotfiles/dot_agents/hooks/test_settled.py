import importlib.util
import io
import json
import os
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(__file__)
TMP = tempfile.mkdtemp()
os.environ["CHECK_RUNS"] = os.path.join(TMP, "runs.jsonl")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load("pre_tool_use", "pre-tool-use.py")
rules_check = hook.CHECKS[1]
settled = rules_check.settled
REAL_RULES = os.path.join(os.path.dirname(HERE), "attention-rules.json")
SESSION = "s1"
TABLE = "\n\n| Option | Effect |\n|---|---|\n| 1 | a |"
CANVAS = "| 2026-11-26 | An HTML canvas stays visible and opens as a tab, not a dialog (7b \"1\"). | Owner, 2026-11-26 |"
OTHER = "| 2026-11-20 | Labels: an item carries size S, M or L, plus gate and debt (3c \"1\"). | Owner, 2026-11-20 |"
NEW = "| 2026-11-27 | Exports are written as CSV files, never PDF (4d \"1\"). | Owner, 2026-11-27 |"
TOPICS = ("sidebar", "tooltip", "backup", "keyboard", "font", "upload", "calendar", "timezone", "avatar", "search",
          "printing", "billing", "invoice", "webhook", "cache", "retry", "spinner", "toast", "banner", "modal",
          "onboarding", "sound", "theme", "zoom", "scroll", "pagination", "filter", "sorting", "logout", "password")
FILLER = [f"| 2026-10-{n % 28 + 1:02d} | The {t} works the way the {t} research note says, with its defaults kept "
          f"({n + 1}x \"1\"). | Owner, 2026-10-{n % 28 + 1:02d} |" for n, t in enumerate(TOPICS)]


def git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
    subprocess.run(["git", "-C", repo, *args], env=env, check=True, capture_output=True)


def field(description, title="Choice"):
    return {"type": "string", "title": title,
            "description": "Ask now: a whole experience.\nNot settled: no ruling says how this view behaves here.\n"
                           + description,
            "enum": ["1. Keep (recommended)", "2. Change"], "default": "1. Keep (recommended)"}


class SettledTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.repo = os.path.join(self.dir, "product")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        self.plan = os.path.join(self.repo, "plan.md")
        self.write_plan([CANVAS, OTHER, *FILLER])
        git(self.repo, "add", "plan.md")
        git(self.repo, "commit", "-qm", "rulings", when="2026-01-01T00:00:00")
        self.log = os.path.join(self.dir, "settled.jsonl")
        self.answers = os.path.join(self.dir, "answers.jsonl")
        open(self.answers, "w").close()
        self.sessions = os.path.join(self.dir, "sessions")
        os.makedirs(os.path.join(self.sessions, SESSION))
        self.turn_began(time.time() - 60)
        with open(REAL_RULES) as f:
            rules = json.load(f)
        rules["settled_check"] = {"mode": "log", "threshold": 0.7, "records": {"product": [self.plan]}}
        self.rules = os.path.join(self.dir, "rules.json")
        self.save_rules(rules)
        os.environ.update({"ATTENTION_RULES": self.rules, "SETTLED_LOG": self.log, "QUESTION_LOG": self.answers,
                           "COPILOT_SESSIONS": self.sessions})

    def tearDown(self):
        for k in ("ATTENTION_RULES", "SETTLED_LOG", "QUESTION_LOG", "COPILOT_SESSIONS"):
            os.environ.pop(k, None)

    def write_plan(self, rows):
        with open(self.plan, "w") as f:
            f.write("# Plan\n\n## Decisions\n\n| Date | Decision | Source |\n|---|---|---|\n" + "\n".join(rows) + "\n")

    def save_rules(self, rules):
        with open(self.rules, "w") as f:
            json.dump(rules, f)

    def turn_began(self, at):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at))
        with open(os.path.join(self.sessions, SESSION, "events.jsonl"), "w") as f:
            f.write(json.dumps({"type": "user.message", "timestamp": stamp, "data": {}}) + "\n")
            f.write(json.dumps({"type": "assistant.turn_start", "timestamp": stamp, "data": {}}) + "\n")

    def ask(self, *descriptions):
        fields = {f"f{i}": field(d, f"{i}a") for i, d in enumerate(descriptions)}
        return hook.decide({"toolName": "ask_user", "cwd": self.repo, "sessionId": SESSION,
                            "toolArgs": {"message": "Context." + TABLE,
                                         "requestedSchema": {"properties": fields}}})

    def logged(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_a_question_repeating_a_ruling_is_logged_with_the_ruling_named_and_passes(self):
        self.assertEqual(self.ask("Should the HTML canvas open in a dialog or as a tab?"), {})
        [row] = self.logged()
        self.assertEqual((row["mode"], row["workspace"], row["kind"]), ("log", "product", "experience"))
        self.assertTrue(row["ruling"].endswith("plan.md:7"), row["ruling"])
        self.assertIn("HTML canvas stays visible", row["ruling_text"])
        self.assertNotIn("Not settled", row["question"])

    def test_a_question_no_ruling_settles_is_not_logged(self):
        self.assertEqual(self.ask("Which colour should the new sparkline in the sidebar use for failed runs?"), {})
        self.assertEqual(self.logged(), [])

    def test_each_field_of_a_form_is_searched_on_its_own(self):
        self.ask("Which colour should the new sparkline use for failed runs?",
                 "Should the HTML canvas open in a dialog or as a tab?")
        [row] = self.logged()
        self.assertIn("canvas", row["question"])

    def test_a_ruling_written_since_the_turn_began_is_not_a_match(self):
        self.write_plan([CANVAS, OTHER, *FILLER, NEW])
        self.assertEqual(self.ask("Should exports be written as CSV files or PDF?"), {})
        self.assertEqual(self.logged(), [])
        git(self.repo, "commit", "-qam", "new ruling", when="2026-01-02T00:00:00")
        self.ask("Should exports be written as CSV files or PDF?")
        self.assertIn("CSV", self.logged()[0]["ruling_text"])

    def test_a_past_answer_of_the_owner_is_a_ruling(self):
        with open(self.answers, "w") as f:
            f.write(json.dumps({"time": "2026-11-20T10:00:00", "workspace": "product",
                                "question": "Which retention period should the audit log keep?",
                                "picked": "recommended"}) + "\n")
            f.write(json.dumps({"time": "2026-11-20T10:00:00", "workspace": "elsewhere",
                                "question": "Which sparkline colour marks failed runs?", "picked": "other"}) + "\n")
        self.ask("Which retention period should the audit log keep?")
        self.assertIn("answered 2026-11-20", self.logged()[0]["ruling_text"])
        self.ask("Which colour should the new sparkline use for failed runs?")
        self.assertEqual(len(self.logged()), 1)

    def test_a_cited_ruling_written_in_the_same_turn_is_refused(self):
        self.write_plan([CANVAS, OTHER, *FILLER, NEW])
        out = self.ask("Exports are settled as CSV (owner, 2026-11-27, 4d); should the file name carry the date?")
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertIn("written since the owner's last message", out["permissionDecisionReason"])
        git(self.repo, "commit", "-qam", "new ruling")
        self.assertEqual(self.ask("Exports are settled as CSV (owner, 2026-11-27, 4d); should the file name carry "
                                  "the date?").get("permissionDecision"), "deny")

    def test_a_cited_ruling_recorded_before_the_turn_passes(self):
        out = self.ask("Labels are settled (owner, 2026-11-20, 3c); should an epic also carry a size?")
        self.assertEqual(out, {})

    def test_a_cited_ruling_no_record_holds_is_refused(self):
        out = self.ask("Should the canvas follow ruling 9zz and open full screen?")
        self.assertIn("cites ruling 9zz, which no recorded ruling holds", out["permissionDecisionReason"])
        out = self.ask("Labels were ruled (owner, 2026-11-21, 3c); should an epic carry a size?")
        self.assertEqual(out.get("permissionDecision"), "deny")

    def test_refuse_mode_names_the_ruling_and_lets_a_question_citing_it_through(self):
        with open(self.rules) as f:
            rules = json.load(f)
        rules["settled_check"]["mode"] = "refuse"
        self.save_rules(rules)
        out = self.ask("Should the HTML canvas open in a dialog or as a tab?")
        self.assertIn("repeats", out["permissionDecisionReason"])
        self.assertIn("plan.md:7", out["permissionDecisionReason"])
        self.assertIn("HTML canvas stays visible", out["permissionDecisionReason"])
        self.assertEqual(self.ask("The canvas opens as a tab (owner, 2026-11-26, 7b); should the HTML canvas tab "
                                  "open in a dialog first?"), {})

    def test_a_failing_search_never_blocks_the_question(self):
        saved = settled.units
        settled.units = lambda *a: 1 / 0
        try:
            self.assertEqual(self.ask("Should the HTML canvas open in a dialog or as a tab?"), {})
        finally:
            settled.units = saved

    def test_review_numbers_the_matches_and_mark_counts_the_share_right(self):
        self.ask("Should the HTML canvas open in a dialog or as a tab?")
        self.ask("Should an item carry a size label S, M or L, plus gate and debt?")
        settled.mark("2026-01-01", {2})
        out = io.StringIO()
        settled.review("2026-01-01", out)
        text = out.getvalue()
        self.assertIn("| 1 (right) |", text)
        self.assertIn("| 2 (wrong) |", text)
        self.assertIn("1 of 2 judged matches were right", text)


class CitationTest(unittest.TestCase):
    def test_citations_take_a_date_and_labels_from_a_parenthesis_naming_the_owner_or_a_ruling(self):
        found = settled.citations("As ruled (owner, 2026-11-25, 2c) and (PLAN, 2026-11-16, ruling 18fo), "
                                  "with ruling 4e, but not (see the 2nd step) or (3 items).")
        self.assertEqual([(c["date"], c["labels"]) for c in found],
                         [("2026-11-25", ["2c"]), ("2026-11-16", ["18fo"]), (None, ["4e"])])


if __name__ == "__main__":
    unittest.main()
