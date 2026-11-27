import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import estimates  # noqa: E402

FAKE_GH = """#!{python}
import json, os, sys, time
with open(os.environ["FAKE_GH_CALLS"], "a") as calls:
    calls.write(json.dumps({{"args": sys.argv[1:], "env": {{k: os.environ.get(k) for k in ("GH_PROMPT_DISABLED", "GH_NO_UPDATE_NOTIFIER", "NO_COLOR")}}, "stdin": sys.stdin.read()}}) + "\\n")
mode = os.environ.get("FAKE_GH_MODE", "used")
if mode == "fail":
    print("HTTP 401: login secret-login-marker, org secret-org-marker", file=sys.stderr)
    sys.exit(4)
if mode == "not_utf8":
    sys.stdout.buffer.write(b"\\xff\\xfe{{")
    sys.exit(0)
if mode == "slow":
    time.sleep(5)
premium = {{"used": {{"has_quota": True, "credits_used": float(os.environ.get("FAKE_GH_USED", "10"))}},
           "missing": {{"has_quota": True, "entitlement": 300, "quota_remaining": 288.5}},
           "no_quota": {{"has_quota": False, "credits_used": 3}},
           "slow": {{"has_quota": True, "credits_used": 1}}}}[mode]
print(json.dumps({{"quota_snapshots": {{"premium_interactions": premium}}}}))
"""


def setUpModule():
    global STUB, SAVED_ENV
    SAVED_ENV = dict(os.environ)
    STUB = tempfile.TemporaryDirectory()
    gh = Path(STUB.name) / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable))
    gh.chmod(0o755)
    os.environ["PATH"] = STUB.name + os.pathsep + os.environ["PATH"]
    os.environ["FAKE_GH_CALLS"] = str(Path(STUB.name) / "calls.jsonl")
    os.environ["ESTIMATES_LOG"] = str(Path(STUB.name) / "log.jsonl")
    os.environ["ESTIMATES_RUN"] = str(Path(STUB.name) / "run.json")


def tearDownModule():
    STUB.cleanup()
    os.environ.clear()
    os.environ.update(SAVED_ENV)


class Isolated(unittest.TestCase):
    """Every state file in a temporary folder, and the environment restored after each test."""

    def setUp(self):
        self.saved_env = dict(os.environ)
        self.dir = tempfile.TemporaryDirectory()
        os.environ["ESTIMATES_LOG"] = str(Path(self.dir.name) / "log.jsonl")
        os.environ["ESTIMATES_RUN"] = str(Path(self.dir.name) / "run.json")
        os.environ["ESTIMATES_DEBUG_ROOTS"] = str(Path(self.dir.name) / "workspaceStorage")
        os.environ["ESTIMATES_CLI_SESSIONS"] = str(Path(self.dir.name) / "session-state")
        os.environ["AMC_HOME"] = str(Path(self.dir.name) / "amc")
        os.environ.pop("COPILOT_AGENT_SESSION_ID", None)
        os.environ.pop("AMC_SESSION_ID", None)
        os.environ["FAKE_GH_MODE"] = "used"
        Path(os.environ["FAKE_GH_CALLS"]).unlink(missing_ok=True)

    def cli_chat(self, session, rows=()):
        folder = Path(os.environ["ESTIMATES_CLI_SESSIONS"]) / session
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "events.jsonl").open("a") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def amc_chat(self, amc_id, copilot_id):
        Path(os.environ["AMC_HOME"]).mkdir(exist_ok=True)
        with sqlite3.connect(Path(os.environ["AMC_HOME"]) / "amc.db") as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT, vendor_session_id TEXT)")
            db.execute("INSERT INTO sessions VALUES (?, ?)", (amc_id, copilot_id))

    def tearDown(self):
        self.dir.cleanup()
        os.environ.clear()
        os.environ.update(self.saved_env)


class CreditsTest(Isolated):
    def test_a_normal_read_takes_credits_used(self):
        self.assertEqual(estimates.read_credits(), (10.0, None))

    def test_gh_gets_exact_arguments_no_prompt_env_no_shell_and_closed_stdin(self):
        real_run = estimates.subprocess.run
        seen = []
        with mock.patch.object(estimates.subprocess, "run", side_effect=lambda *a, **k: seen.append((a, k)) or real_run(*a, **k)):
            estimates.read_credits()
        [(args, kwargs)] = seen
        self.assertEqual(args[0], ["gh", "api", "/copilot_internal/user"])
        self.assertFalse(kwargs.get("shell", False))
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        [call] = [json.loads(line) for line in Path(os.environ["FAKE_GH_CALLS"]).read_text().splitlines()]
        self.assertEqual(call, {"args": ["api", "/copilot_internal/user"], "env": {"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}, "stdin": ""})

    def test_a_missing_credits_used_is_unknown_never_derived_from_entitlement(self):
        os.environ["FAKE_GH_MODE"] = "missing"
        self.assertEqual(estimates.read_credits(), (None, "no-figure"))

    def test_parse_refuses_no_quota_and_a_bad_figure(self):
        premium = lambda p: {"quota_snapshots": {"premium_interactions": p}}
        self.assertEqual(estimates.parse_credits(premium({"has_quota": True, "credits_used": -1})), (None, "no-figure"))
        self.assertEqual(estimates.parse_credits(premium({"credits_used": float("inf"), "entitlement": 5, "quota_remaining": 2})), (None, "no-figure"))
        self.assertEqual(estimates.parse_credits(premium({"has_quota": True, "credits_used": True})), (None, "no-figure"))
        self.assertEqual(estimates.parse_credits({}), (None, "no-quota"))
        self.assertEqual(estimates.parse_credits(premium({"credits_used": 0})), (0, None))

    def test_has_quota_false_is_unknown(self):
        os.environ["FAKE_GH_MODE"] = "no_quota"
        self.assertEqual(estimates.read_credits(), (None, "no-quota"))

    def test_a_non_zero_exit_is_a_code_and_never_stores_or_prints_gh_stderr(self):
        os.environ["FAKE_GH_MODE"] = "fail"
        self.assertEqual(estimates.read_credits(), (None, "gh-exit-4"))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            estimates.main(["start", "--id", "s", "--kind", "fix", "--estimate", "4", "--method", "rounds"])
            estimates.main(["end", "--id", "s"])
            estimates.main(["report"])
        everything = out.getvalue() + err.getvalue() + Path(os.environ["ESTIMATES_LOG"]).read_text()
        self.assertNotIn("marker", everything)
        self.assertEqual(estimates.completed(estimates.read())[0]["credits_unknown"], "start:gh-exit-4 end:gh-exit-4")

    def test_output_that_is_not_utf8_is_bad_json_and_never_stops_end(self):
        os.environ["FAKE_GH_MODE"] = "not_utf8"
        self.assertEqual(estimates.read_credits(), (None, "bad-json"))
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "b", "--kind", "fix", "--estimate", "4", "--method", "rounds"])
            self.assertEqual(estimates.main(["end", "--id", "b"]), 0)
        self.assertEqual(estimates.completed(estimates.read())[0]["credits_unknown"], "start:bad-json end:bad-json")

    def test_gh_missing_from_path_is_unknown(self):
        os.environ["PATH"] = self.dir.name
        self.assertEqual(estimates.read_credits(), (None, "gh-missing"))

    def test_a_timeout_is_unknown_and_never_blocks_start_or_end(self):
        os.environ["FAKE_GH_MODE"] = "slow"
        saved, estimates.CREDITS_TIMEOUT = estimates.CREDITS_TIMEOUT, 0.5
        try:
            self.assertEqual(estimates.read_credits(), (None, "timeout"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(estimates.main(["start", "--id", "t", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--credits", "2"]), 0)
                self.assertEqual(estimates.main(["end", "--id", "t"]), 0)
        finally:
            estimates.CREDITS_TIMEOUT = saved
        [item] = estimates.completed(estimates.read())
        self.assertIsNone(item["credits_actual"])
        self.assertEqual(item["credits_unknown"], "start:timeout end:timeout")

    def chat_log(self, session, rows):
        folder = Path(self.dir.name) / "workspaceStorage" / "ws1" / "GitHub.copilot-chat" / "debug-logs" / session
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "main.jsonl").open("a") as f:
            for ts, nano in rows:
                f.write(json.dumps({"ts": ts, "type": "llm_request", "attrs": {"copilotUsageNanoAiu": nano}}) + "\n")
            f.write(json.dumps({"ts": rows[0][0], "type": "tool_call", "attrs": {"copilotUsageNanoAiu": 9e9}}) + "\n")

    def test_an_item_with_a_session_takes_its_credits_from_that_chat_log_in_its_window_only(self):
        ms = lambda: datetime.now(timezone.utc).timestamp() * 1000
        self.chat_log("chat-a", [(ms() - 60_000, 7e9)])
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "w", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "chat-a"])
            self.chat_log("chat-a", [(ms(), 1.5e9), (ms(), 2.25e9), (ms() + 3_600_000, 5e9)])
            os.environ["FAKE_GH_USED"] = "500"
            estimates.main(["end", "--id", "w"])
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["session"], item["credits_actual"], item["credits_source"]), ("chat-a", 3.75, "chat log"))
        self.assertEqual(estimates.credits_report([item], [item, {**item, "id": "other"}])["items"][0].get("overlaps"), None)

    def test_a_chat_items_actual_leaves_out_the_time_its_questions_waited_and_keeps_wall_time(self):
        t0 = datetime(2026, 11, 12, 18, 0, tzinfo=timezone.utc)
        ms = lambda minutes: (t0 + timedelta(minutes=minutes)).timestamp() * 1000
        folder = Path(self.dir.name) / "workspaceStorage" / "ws1" / "GitHub.copilot-chat" / "debug-logs" / "chat-q"
        folder.mkdir(parents=True, exist_ok=True)
        rows = [("vscode_askQuestions", -5, 10), ("vscode_askQuestions", 20, 6), ("run_in_terminal", 30, 8), ("vscode_askQuestions", 35, 30)]
        (folder / "main.jsonl").write_text("".join(json.dumps({"ts": ms(m), "dur": d * 60_000, "type": "tool_call", "name": n}) + "\n" for n, m, d in rows))
        with contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(estimates, "now", return_value=t0):
                estimates.main(["start", "--id", "q", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "chat-q"])
            with mock.patch.object(estimates, "now", return_value=t0 + timedelta(minutes=40)):
                estimates.main(["end", "--id", "q"])
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["actual"], item["wall_min"]), (24.0, 40.0))

    def test_a_cli_chat_items_actual_leaves_out_its_question_waits_and_repause_fixes_older_items_once(self):
        t0 = datetime(2026, 11, 25, 8, 0, tzinfo=timezone.utc)
        root = Path(os.environ["ESTIMATES_CLI_SESSIONS"])
        stamp = lambda minutes: (t0 + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")
        def events(session, calls):
            (root / session).mkdir(parents=True)
            rows = []
            for n, (tool, start, end) in enumerate(calls):
                rows.append({"type": "tool.execution_start", "timestamp": stamp(start), "data": {"toolCallId": f"c{n}", "toolName": tool}})
                rows.append({"type": "tool.execution_complete", "timestamp": stamp(end), "data": {"toolCallId": f"c{n}"}})
            (root / session / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        events("cli-a", [("ask_user", 5, 65), ("bash", 70, 80), ("ask_user", 85, 85.001), ("ask_user", 90, 95)])
        with contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(estimates, "now", return_value=t0):
                estimates.main(["start", "--id", "a", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "cli-a"])
            with mock.patch.object(estimates, "now", return_value=t0 + timedelta(minutes=100)):
                estimates.main(["end", "--id", "a"])
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["actual"], item["wall_min"], item["paused_min"], item["questions"]), (35.0, 100.0, 65.0, 2))

        events("cli-b", [("ask_user", 10, 40)])
        Path(os.environ["AMC_HOME"]).mkdir()
        with sqlite3.connect(Path(os.environ["AMC_HOME"]) / "amc.db") as db:
            db.execute("CREATE TABLE sessions (id TEXT, vendor_session_id TEXT)")
            db.execute("INSERT INTO sessions VALUES ('amc-chat-b', 'cli-b')")
        with open(os.environ["ESTIMATES_LOG"], "a") as f:
            f.write(json.dumps({"event": "start", "id": "b", "kind": "fix", "estimate": 4, "method": "rounds", "session": "amc-chat-b", "at": stamp(0)}) + "\n")
            f.write(json.dumps({"event": "end", "id": "b", "at": stamp(50)}) + "\n")
        self.assertEqual(estimates.completed(estimates.read())[-1]["actual"], 50.0)
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["repause"])
            estimates.main(["repause"])
        self.assertEqual(sum(1 for r in estimates.read() if r["event"] == "pause"), 1)
        b = estimates.completed(estimates.read())[-1]
        self.assertEqual((b["actual"], b["wall_min"], b["paused_min"], b["questions"]), (20.0, 50.0, 30.0, 1))

    def test_a_cli_chat_items_credits_come_from_its_own_events_log_in_its_window_only(self):
        t0 = datetime(2026, 11, 25, 8, 0, tzinfo=timezone.utc)
        usage = lambda minutes, nano: {"type": "session.usage_record", "timestamp": (t0 + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z"), "data": {"usage": {"copilotUsage": {"totalNanoAiu": nano}}}}
        self.cli_chat("cli-c", [usage(-1, 9e9), usage(2, 1.5e9), usage(5, 2.25e9), usage(11, 9e9), {"type": "tool.execution_start", "timestamp": "2026-11-25T08:03:00Z", "data": {"totalNanoAiu": 9e9}}])
        with contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(estimates, "now", return_value=t0):
                estimates.main(["start", "--id", "c", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "cli-c"])
            with mock.patch.object(estimates, "now", return_value=t0 + timedelta(minutes=10)):
                estimates.main(["end", "--id", "c"])
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["credits_actual"], item["credits_source"]), (3.75, "chat log"))

    def past_item(self, item_id, model, effort, size, spent, minute):
        t0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)
        at = lambda m: (t0 + timedelta(minutes=m)).isoformat().replace("+00:00", "Z")
        self.cli_chat(f"chat-{item_id}", [{"type": "session.model_change", "timestamp": at(-1), "data": {"newModel": model, "reasoningEffort": effort}},
                                           {"type": "session.usage_record", "timestamp": at(1), "data": {"usage": {"copilotUsage": {"totalNanoAiu": spent * 1e9}}}}])
        with contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(estimates, "now", return_value=t0):
                estimates.main(["start", "--id", item_id, "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", f"chat-{item_id}", "--size", size, "--credits", "0"])
            with mock.patch.object(estimates, "now", return_value=t0 + timedelta(minutes=2)):
                estimates.main(["end", "--id", item_id])

    def test_start_estimates_credits_from_past_items_on_the_same_model_effort_and_size(self):
        for n, spent in enumerate((100, 200, 300, 400)):
            self.past_item(f"m{n}", "opus", "high", "M", spent, n * 10)
        self.past_item("s0", "opus", "high", "S", 5, 50)
        self.past_item("low", "opus", "medium", "M", 7, 60)
        self.past_item("gpt", "gpt", "high", "M", 9, 70)
        self.cli_chat("now", [{"type": "session.model_change", "timestamp": "2026-11-21T08:00:00Z", "data": {"newModel": "opus", "reasoningEffort": "high"}}])
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "new", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "now", "--size", "M"])
        start = estimates.read()[-1]
        self.assertEqual((start["model"], start["effort"], start["size"]), ("opus", "high", "M"))
        self.assertEqual((start["credits_estimate"], start["credits_high"], start["credits_method"]), (200, 300, "history of 4 by model+effort+size"))

    def test_too_few_same_size_items_fall_back_to_model_and_effort_and_too_few_give_none(self):
        for n, (size, spent) in enumerate((("S", 10), ("S", 20), ("L", 30), ("L", 40), ("M", 50))):
            self.past_item(f"p{n}", "opus", "high", size, spent, n * 10)
        self.cli_chat("now", [{"type": "session.model_change", "timestamp": "2026-11-21T08:00:00Z", "data": {"newModel": "opus", "reasoningEffort": "high"}}])
        self.cli_chat("other", [{"type": "session.model_change", "timestamp": "2026-11-21T08:00:00Z", "data": {"newModel": "opus", "reasoningEffort": "low"}}])
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "a", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "now", "--size", "M"])
            estimates.main(["drop", "--id", "a", "--reason", "test"])
            estimates.main(["start", "--id", "b", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "other", "--size", "M"])
        a, b = [r for r in estimates.read() if r["event"] == "start"][-2:]
        self.assertEqual((a["credits_estimate"], a["credits_method"]), (30, "history of 5 by model+effort"))
        self.assertIsNone(b["credits_estimate"])
        self.assertNotIn("credits_method", b)

    def test_a_how_record_adds_model_effort_and_size_to_an_older_item(self):
        for n in range(3):
            self.past_item(f"o{n}", "opus", "high", "M", 100 * (n + 1), n * 10)
        records = estimates.read()
        for r in records:
            if r["event"] == "start":
                for k in ("model", "effort", "size"):
                    r.pop(k)
        ends = [r for r in records if r["event"] == "end"]
        records += [{"event": "how", "id": e["id"], "for": e["at"], "model": "opus", "effort": "high", "size": "M"} for e in ends[:2]]
        self.assertEqual(estimates.credit_history(records, "opus", "high", "M"), None)
        records.append({"event": "how", "id": ends[2]["id"], "for": ends[2]["at"], "model": "opus", "effort": "high", "size": "M"})
        self.assertEqual(estimates.credit_history(records, "opus", "high", "M")["credits_estimate"], 200)

    def test_start_records_an_amc_chat_by_its_copilot_session_and_defaults_to_this_shells_chat(self):
        self.amc_chat("amc-chat-d", "cli-d")
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "d", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "amc-chat-d"])
            estimates.main(["end", "--id", "d"])
            os.environ["COPILOT_AGENT_SESSION_ID"] = "cli-e"
            estimates.main(["start", "--id", "e", "--kind", "fix", "--estimate", "4", "--method", "rounds"])
        starts = [r for r in estimates.read() if r["event"] == "start"]
        self.assertEqual([r.get("session") for r in starts], ["cli-d", "cli-e"])

    def test_start_takes_the_session_of_the_run_it_belongs_to(self):
        self.cli_chat("chat-b")
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["arm", "--run", "r1", "--until", "23:59", "--session", "chat-b"])
            estimates.main(["start", "--id", "x", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--run", "r1"])
        self.assertEqual(estimates.read()[-1]["session"], "chat-b")

    def test_a_session_with_no_chat_log_falls_back_to_the_account_counter(self):
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "y", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--session", "no-such-chat"])
            os.environ["FAKE_GH_USED"] = "12.5"
            estimates.main(["end", "--id", "y"])
        [item] = estimates.completed(estimates.read())
        self.assertEqual(item["credits_actual"], 2.5)
        self.assertNotIn("credits_source", item)

    def test_start_and_end_read_the_figure_and_store_the_delta(self):
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "c", "--kind", "fix", "--estimate", "4", "--method", "rounds", "--credits", "3"])
            os.environ["FAKE_GH_USED"] = "12.5"
            estimates.main(["end", "--id", "c"])
        start, end = estimates.read()
        self.assertEqual((start["credits_estimate"], start["credits_at_start"], end["credits_at_end"], end["credits_actual"]), (3.0, 10.0, 12.5, 2.5))
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["credits_estimate"], item["credits_actual"]), (3.0, 2.5))
        self.assertNotIn("credits_unknown", item)

    def test_a_failed_read_at_start_marks_the_item_unknown_but_stamps_it(self):
        os.environ["FAKE_GH_MODE"] = "fail"
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "u", "--kind", "fix", "--estimate", "4", "--method", "rounds"])
        os.environ["FAKE_GH_MODE"] = "used"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(estimates.main(["end", "--id", "u"]), 0)
        [item] = estimates.completed(estimates.read())
        self.assertEqual((item["actual"] >= 0, item["credits_actual"]), (True, None))
        self.assertEqual(item["credits_unknown"], "start:gh-exit-4")

    def test_a_second_end_appends_a_record_and_exits_zero_as_before(self):
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["start", "--id", "d", "--kind", "fix", "--estimate", "4", "--method", "rounds"])
            self.assertEqual(estimates.main(["end", "--id", "d"]), 0)
            self.assertEqual(estimates.main(["end", "--id", "d"]), 0)
        self.assertEqual([r["event"] for r in estimates.read()], ["start", "end", "end"])
        self.assertNotIn("credits_at_end", estimates.read()[2])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(estimates.main(["end", "--id", "never-started"]), 1)

    def test_a_chat_item_cannot_start_while_another_in_its_run_is_open(self):
        start = lambda i, kind="feature", run="r": estimates.main(["start", "--id", i, "--kind", kind, "--estimate", "8", "--method", "rounds", "--run", run])
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(start("a"), 0)
            self.assertEqual(start("b"), 1)
            self.assertEqual(start("w", kind="worker-build"), 0)
            self.assertEqual(start("c", run="other"), 0)
            self.assertEqual(start("a"), 0)
            estimates.main(["end", "--id", "a"])
            self.assertEqual(start("b"), 0)
        self.assertIn("a is still open", err.getvalue())
        self.assertEqual([r["id"] for r in estimates.read() if r["event"] == "start"], ["a", "w", "c", "a", "b"])

    def test_free_text_in_a_start_record_never_reaches_the_end_record_or_the_report(self):
        estimates.append({"event": "start", "id": "f", "kind": "fix", "estimate": 4, "run": "r", "credits_at_start": None, "credits_unknown": "at start: gh exited 4: login secret-login-marker", "at": datetime.now(timezone.utc).isoformat()})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(estimates.main(["end", "--id", "f"]), 0)
            estimates.main(["report", "--run", "r"])
        self.assertEqual(estimates.read()[1]["credits_unknown"], "start:unknown")
        self.assertNotIn("marker", out.getvalue())
        self.assertEqual(estimates.known_reasons("start:timeout end:gh-exit-4"), "start:timeout end:gh-exit-4")
        self.assertEqual(estimates.known_reasons("end: secret-org-marker"), "unknown")

    def test_an_id_started_then_added_is_not_running_and_marks_no_later_item(self):
        start = datetime.now(timezone.utc) - timedelta(minutes=30)
        at = lambda minutes: (start + timedelta(minutes=minutes)).isoformat()
        estimates.append({"event": "start", "id": "s", "kind": "fix", "estimate": 5, "run": "r1", "at": at(0)})
        estimates.main(["add", "--id", "s", "--kind", "fix", "--estimate", "5", "--actual", "4", "--method", "rounds", "--run", "r1", "--at", at(4)])
        estimates.append({"event": "start", "id": "later", "kind": "fix", "estimate": 5, "run": "r1", "at": at(10)})
        estimates.append({"event": "end", "id": "later", "credits_actual": 1, "at": at(15)})
        self.assertEqual(estimates.running(estimates.read(), datetime.now(timezone.utc)), [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["report", "--run", "r1"])
        rows = {r["id"]: r for r in json.loads(out.getvalue())["credits"]["items"]}
        self.assertNotIn("overlaps", rows["later"])

    def test_an_item_overlapping_one_still_open_is_marked(self):
        start = datetime.now(timezone.utc) - timedelta(minutes=10)
        at = lambda minutes: (start + timedelta(minutes=minutes)).isoformat()
        for r in [
            {"event": "start", "id": "a", "kind": "fix", "estimate": 5, "run": "r1", "at": at(0)},
            {"event": "start", "id": "b", "kind": "fix", "estimate": 5, "run": "r1", "at": at(2)},
            {"event": "end", "id": "a", "credits_actual": 1, "at": at(5)},
        ]:
            estimates.append(r)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["report", "--run", "r1"])
        credits = json.loads(out.getvalue())["credits"]
        self.assertEqual([(r["id"], r.get("overlaps")) for r in credits["items"]], [("a", ["b"])])

    def test_report_lists_items_open_more_than_a_day_and_not_closed_ones(self):
        now = datetime.now(timezone.utc)
        at = lambda hours: (now - timedelta(hours=hours)).isoformat()
        for r in [
            {"event": "start", "id": "stale", "kind": "fix", "estimate": 5, "run": "old", "at": at(50)},
            {"event": "start", "id": "dropped", "kind": "fix", "estimate": 5, "run": "old", "at": at(49)},
            {"event": "drop", "id": "dropped", "reason": "covered", "at": at(48)},
            {"event": "start", "id": "ended", "kind": "fix", "estimate": 5, "run": "old", "at": at(47)},
            {"event": "end", "id": "ended", "at": at(46)},
            {"event": "start", "id": "today", "kind": "fix", "estimate": 5, "run": "new", "at": at(2)},
        ]:
            estimates.append(r)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["report"])
        self.assertEqual(json.loads(out.getvalue())["left_open"], [{"id": "stale", "run": "old", "started": at(50)}])

    def test_report_for_one_run_marks_an_overlap_with_another_runs_item(self):
        at = lambda minutes: datetime(2026, 10, 28, 9, minutes, tzinfo=timezone.utc).isoformat()
        for r in [
            {"event": "start", "id": "mine", "kind": "fix", "estimate": 5, "run": "r1", "at": at(0)},
            {"event": "start", "id": "theirs", "kind": "fix", "estimate": 5, "run": "r2", "at": at(2)},
            {"event": "end", "id": "mine", "credits_actual": 1, "at": at(5)},
            {"event": "end", "id": "theirs", "credits_actual": 1, "at": at(7)},
        ]:
            estimates.append(r)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["report", "--run", "r1"])
        credits = json.loads(out.getvalue())["credits"]
        self.assertEqual([(r["id"], r["overlaps"]) for r in credits["items"]], [("mine", ["theirs"])])
        self.assertEqual(credits["items_overlapping"], 1)

    def test_report_shows_credits_beside_minutes_and_marks_overlapping_items(self):
        at = lambda minutes: datetime(2026, 10, 28, 9, minutes, tzinfo=timezone.utc).isoformat()
        records = [
            {"event": "start", "id": "a", "kind": "fix", "estimate": 5, "credits_estimate": 2, "credits_at_start": 10, "at": at(0)},
            {"event": "start", "id": "b", "kind": "fix", "estimate": 5, "credits_estimate": 1, "credits_at_start": 11, "at": at(4)},
            {"event": "end", "id": "a", "credits_at_end": 14, "credits_actual": 4, "at": at(6)},
            {"event": "end", "id": "b", "credits_at_end": 15, "credits_actual": 4, "at": at(8)},
            {"event": "start", "id": "c", "kind": "feature", "estimate": 5, "credits_estimate": 3, "credits_at_start": 15, "at": at(8)},
            {"event": "end", "id": "c", "credits_actual": None, "credits_unknown": "end:gh-missing", "at": at(10)},
        ]
        for r in records:
            estimates.append(r)
        credits = estimates.report(estimates.completed(estimates.read()))["credits"]
        rows = {r["id"]: r for r in credits["items"]}
        self.assertEqual((rows["a"]["overlaps"], rows["b"]["overlaps"]), (["b"], ["a"]))
        self.assertNotIn("overlaps", rows["c"])
        self.assertEqual((rows["a"]["minutes_actual"], rows["a"]["credits_estimate"], rows["a"]["credits_actual"]), (6.0, 2, 4))
        self.assertEqual(rows["c"]["credits_unknown"], "end:gh-missing")
        self.assertEqual({k: credits[k] for k in ("estimated", "actual", "items_estimated", "items_measured", "items_overlapping")}, {"estimated": 6, "actual": 8, "items_estimated": 3, "items_measured": 2, "items_overlapping": 2})


class WorkerImportTest(Isolated):
    ROUNDS = [
        {"name": f"item{n}", "kind": "build", "start": f"2026-10-28T09:{n:02d}:00+00:00", "wall_min": 10.0 + n, "credits": 100.5 + n}
        for n in range(6)
    ] + [
        {"name": "item0-review", "kind": "review", "start": "2026-10-28T10:00:00+00:00", "wall_min": 6.0, "credits": 20.0},
        {"name": "item0-fix", "kind": "fix", "start": "2026-10-28T10:10:00+00:00", "wall_min": 8.0, "credits": None},
        {"name": "item0-merge", "kind": "merge", "start": "2026-10-28T10:30:00+00:00", "wall_min": 1.0, "credits": 1.0},
    ]

    def stub_mine(self):
        path = Path(self.dir.name) / "mine.py"
        path.write_text("import json, sys\nprint(json.dumps({'rounds': %r}))\n" % (self.ROUNDS,))
        os.environ["MINE_PY"] = str(path)
        return Path(self.dir.name) / "run-a"

    def test_import_logs_worker_kinds_with_credits_from_the_workers_log(self):
        run = self.stub_mine()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(estimates.main(["import-run", str(run)]), 0)
        self.assertEqual(json.loads(out.getvalue())["imported"], 8)
        items = estimates.completed(estimates.read())
        self.assertEqual({i["kind"] for i in items}, {"worker-build", "worker-review", "worker-fix"})
        build = next(i for i in items if i["id"] == "item1")
        self.assertEqual((build["actual"], build["credits_actual"], build["run"]), (11.0, 101.5, "run-a"))
        fix = next(i for i in items if i["id"] == "item0-fix")
        self.assertIsNone(fix["credits_actual"])
        self.assertEqual(fix["credits_unknown"], "not-read")

    def test_importing_twice_adds_nothing(self):
        run = self.stub_mine()
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["import-run", str(run)])
            estimates.main(["import-run", str(run)])
        self.assertEqual(len(estimates.completed(estimates.read())), 8)

    def test_estimate_for_a_worker_kind_answers_from_imported_history_apart_from_in_chat_kinds(self):
        run = self.stub_mine()
        estimates.append({"event": "done", "id": "chat", "kind": "fix", "estimate": 5, "actual": 4, "method": "history", "at": "2026-10-28T09:00:00+00:00"})
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["import-run", str(run)])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["estimate", "--kind", "worker-build", "--days", "100000"])
        answer = json.loads(out.getvalue())
        self.assertEqual((answer["n"], answer["guess"], answer["p50"]), (6, False, 12.0))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["estimate", "--kind", "fix", "--days", "100000"])
        self.assertEqual(json.loads(out.getvalue())["n"], 1)

    def test_import_logs_active_minutes_as_the_actual_and_keeps_wall_minutes(self):
        self.ROUNDS = [{"name": "slow", "kind": "build", "start": "2026-10-28T09:00:00+00:00", "wall_min": 500.0, "active_min": 40.0, "credits": 1.0}]
        run = self.stub_mine()
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["import-run", str(run)])
        item = estimates.completed(estimates.read())[0]
        self.assertEqual((item["actual"], item["wall_min"]), (40.0, 500.0))

    def test_an_imported_id_replaces_its_hand_logged_row_but_keeps_its_estimate(self):
        self.ROUNDS = [{"name": "item1", "kind": "build", "start": "2026-10-28T09:00:00+00:00", "wall_min": 30.0, "active_min": 30.0, "credits": 1.0}]
        run = self.stub_mine()
        estimates.append({"event": "done", "id": "item1", "kind": "worker-build", "estimate": 25, "actual": 90, "method": "history", "at": "2026-10-28T12:00:00+00:00"})
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["import-run", str(run)])
        items = estimates.completed(estimates.read())
        self.assertEqual([(i["id"], i["actual"], i["estimate"], i.get("imported")) for i in items], [("item1", 30.0, 25, True)])

    def test_report_labels_log_credits_and_never_marks_them_overlapping(self):
        run = self.stub_mine()
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["import-run", str(run)])
        items = estimates.completed(estimates.read())
        credits = estimates.report(items)["credits"]
        self.assertEqual(credits["items_overlapping"], 0)
        self.assertEqual({r["credits_source"] for r in credits["items"]}, {"log"})

    def test_account_counter_items_are_labelled_as_such(self):
        estimates.append({"event": "done", "id": "x", "kind": "fix", "estimate": 5, "actual": 5, "credits_actual": 3, "at": "2026-10-28T09:00:00+00:00"})
        row = estimates.report(estimates.completed(estimates.read()))["credits"]["items"][0]
        self.assertEqual(row["credits_source"], "account counter")


class EstimatesTest(Isolated):
    def test_start_and_end_pair_into_an_actual(self):
        start = datetime(2026, 10, 25, 9, 0, tzinfo=timezone.utc)
        estimates.append({"event": "start", "id": "a", "kind": "fix", "estimate": 5, "run": "r", "at": start.isoformat()})
        estimates.append({"event": "end", "id": "a", "at": (start + timedelta(minutes=7, seconds=30)).isoformat()})
        [item] = estimates.completed(estimates.read())
        self.assertEqual(item["actual"], 7.5)
        self.assertEqual(item["kind"], "fix")

    def test_an_end_without_a_start_is_ignored(self):
        estimates.append({"event": "end", "id": "b", "at": datetime.now(timezone.utc).isoformat()})
        self.assertEqual(estimates.completed(estimates.read()), [])

    def test_a_dropped_item_counts_in_no_history_whether_open_or_finished(self):
        start = datetime(2026, 10, 26, 18, 0, tzinfo=timezone.utc)
        at = lambda minutes: (start + timedelta(minutes=minutes)).isoformat()
        estimates.append({"event": "start", "id": "a", "kind": "fix", "estimate": 4, "run": "r", "at": at(0)})
        estimates.append({"event": "end", "id": "a", "at": at(0)})
        estimates.append({"event": "drop", "id": "a", "reason": "covered by b", "at": at(1)})
        estimates.append({"event": "start", "id": "c", "kind": "fix", "estimate": 4, "run": "r", "at": at(1)})
        estimates.append({"event": "drop", "id": "c", "reason": "covered by b", "at": at(2)})
        estimates.append({"event": "start", "id": "a", "kind": "fix", "estimate": 4, "run": "r2", "at": at(3)})
        estimates.append({"event": "end", "id": "a", "at": at(9)})
        estimates.append({"event": "drop", "id": "never-started", "reason": "covered by b", "at": at(9)})
        self.assertEqual([(i["id"], i["run"], i["actual"]) for i in estimates.completed(estimates.read())], [("a", "r2", 6.0)])

    def test_command_line_drop_closes_an_item(self):
        estimates.main(["start", "--id", "x", "--kind", "check", "--estimate", "4", "--method", "history"])
        self.assertEqual(estimates.main(["drop", "--id", "x", "--reason", "covered by y"]), 0)
        self.assertEqual(estimates.completed(estimates.read()), [])
        self.assertEqual(estimates.main(["end", "--id", "x"]), 1)

    def test_a_time_with_no_zone_is_local_and_compares_with_zoned_ones(self):
        estimates.main(["add", "--id", "n", "--kind", "fix", "--estimate", "4", "--actual", "5", "--method", "history", "--at", "2026-10-27T13:06:00"])
        estimates.append({"event": "done", "id": "m", "kind": "fix", "estimate": 4, "actual": 6, "method": "history", "at": "2026-10-27T13:25:00"})
        estimates.append({"event": "done", "id": "z", "kind": "fix", "estimate": 4, "actual": 7, "method": "history", "at": datetime.now(timezone.utc).isoformat()})
        self.assertIsNotNone(datetime.fromisoformat(estimates.read()[0]["at"]).tzinfo)
        self.assertEqual(len(estimates.recent(estimates.completed(estimates.read()), 100000)), 3)

    def test_kind_estimate_needs_five_items(self):
        items = [{"kind": "fix", "actual": a} for a in (2, 4, 4, 5)]
        self.assertTrue(estimates.kind_estimate(items, "fix")["guess"])
        items.append({"kind": "fix", "actual": 18})
        self.assertEqual(estimates.kind_estimate(items, "fix"), {"kind": "fix", "n": 5, "p50": 4, "p90": 18, "guess": False})

    def test_forecast_divides_judged_estimates_by_judged_history(self):
        history = [{"kind": "fix", "estimate": 20, "actual": 5} for _ in range(5)]
        plan = [{"id": str(i), "kind": "fix", "estimate": 20, "method": "judged"} for i in range(6)]
        result = estimates.forecast(plan, window=60, items=history, runs=50, seed=1)
        self.assertEqual(result["total_p50"], 30.0)
        self.assertEqual(result["fit_p50"], 6)
        self.assertEqual(result["chance_all_fit"], 1.0)

    def test_history_estimates_are_not_corrected_a_second_time(self):
        history = [{"kind": "fix", "estimate": 24, "actual": 6} for _ in range(5)]
        plan = [{"id": str(i), "kind": "fix", "estimate": 6, "method": "history"} for i in range(3)]
        result = estimates.forecast(plan, window=60, items=history, runs=20, seed=1)
        self.assertEqual(result["total_p50"], 18.0)

    def test_forecast_without_history_takes_estimates_as_given(self):
        plan = [{"id": "a", "kind": "fix", "estimate": 40, "method": "rounds"}, {"id": "b", "kind": "fix", "estimate": 40, "method": "history"}]
        result = estimates.forecast(plan, window=60, items=[], runs=10, seed=1)
        self.assertEqual((result["total_p50"], result["fit_p50"], result["history"]), (80.0, 1, 0))

    def test_forecast_skips_logged_items_without_an_estimate(self):
        history = [{"kind": "fix", "estimate": 20, "actual": 5} for _ in range(5)] + [{"kind": "fix", "estimate": None, "actual": 7}]
        plan = [{"id": "a", "kind": "fix", "estimate": 20, "method": "judged"}]
        result = estimates.forecast(plan, window=60, items=history, runs=10, seed=1)
        self.assertEqual(result["total_p50"], 5.0)

    def fixed_plan(self, specs):
        return [{"id": i, "kind": k, "estimate": 10, "method": "rounds"} | extra for i, k, extra in specs]

    def test_one_slot_gives_the_old_sequential_numbers(self):
        history = [{"kind": k, "estimate": 20, "actual": a} for k in ("worker-build", "fix") for a in (3, 5, 8, 13, 40)]
        plan = [{"id": str(n), "kind": ("worker-build", "fix")[n % 2], "estimate": 10, "method": ("history", "judged")[n % 3 % 2]} for n in range(8)]
        result = estimates.forecast(plan, window=60, items=history, runs=200, seed=7)
        rng = estimates.random.Random(7)
        actuals = {k: [i["actual"] for i in history if i["kind"] == k] for k in ("worker-build", "fix")}
        pool = estimates.velocities(history, "judged")
        totals, fits = [], []
        for _ in range(200):
            elapsed, fitted = 0.0, 0
            for item in plan:
                if item["method"] == "history":
                    elapsed += rng.choice(actuals[item["kind"]])
                else:
                    elapsed += item["estimate"] / rng.choice(pool)
                fitted += elapsed <= 60
            totals.append(elapsed)
            fits.append(fitted)
        self.assertEqual(result["slots"], 1)
        self.assertEqual(result["total_p50"], round(estimates.percentile(totals, 50), 1))
        self.assertEqual(result["total_p90"], round(estimates.percentile(totals, 90), 1))
        self.assertEqual((result["fit_p50"], result["fit_p10"]), (estimates.percentile(fits, 50), estimates.percentile(fits, 10)))
        self.assertEqual(result["sequential_p50"], result["total_p50"])

    def test_three_equal_workers_on_three_slots_take_one_items_time(self):
        plan = self.fixed_plan([(c, "worker-build", {}) for c in "abc"])
        result = estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=3)
        self.assertEqual((result["total_p50"], result["sequential_p50"], result["chance_all_fit"]), (10.0, 30.0, 1.0))
        self.assertEqual(estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=2)["total_p50"], 20.0)

    def test_after_holds_an_item_back(self):
        plan = self.fixed_plan([("a", "worker-build", {}), ("b", "worker-build", {"after": ["a"]}), ("c", "worker-build", {})])
        result = estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=3)
        self.assertEqual((result["total_p50"], result["fit_p50"]), (20.0, 2))

    def test_an_item_without_a_slot_takes_none(self):
        workers = [(c, "worker-build", {}) for c in "abc"]
        plan = self.fixed_plan(workers + [("r", "worker-review", {"slot": False}), ("s", "worker-review", {"slot": False})])
        self.assertEqual(estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=3)["total_p50"], 10.0)
        slotted = self.fixed_plan(workers + [("r", "worker-review", {})])
        self.assertEqual(estimates.forecast(slotted, window=15, items=[], runs=10, seed=1, slots=3)["total_p50"], 20.0)

    def test_a_blocked_item_holds_no_slot(self):
        plan = self.fixed_plan([("a", "worker-build", {"estimate": 100}), ("b", "worker-build", {"after": ["a"]}), ("c", "worker-build", {"estimate": 100})])
        result = estimates.forecast(plan, window=105, items=[], runs=10, seed=1, slots=2)
        self.assertEqual((result["total_p50"], result["fit_p50"]), (110.0, 2))
        self.assertEqual(estimates.forecast(plan, window=100, items=[], runs=10, seed=1, slots=2)["fit_p50"], 2)

    def test_the_chat_lane_runs_its_items_one_at_a_time(self):
        plan = self.fixed_plan([("a", "fix", {}), ("b", "check", {}), ("w", "worker-build", {})])
        result = estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=3)
        self.assertEqual((result["total_p50"], result["fit_p50"]), (20.0, 2))

    def test_an_unknown_after_id_fails_and_names_it(self):
        plan = self.fixed_plan([("a", "worker-build", {"after": ["ghost"]})])
        with self.assertRaisesRegex(ValueError, "ghost"):
            estimates.forecast(plan, window=15, items=[], runs=10, seed=1, slots=3)
        path = Path(self.dir.name) / "plan.json"
        path.write_text(json.dumps(plan))
        self.assertEqual(estimates.main(["forecast", "--plan", str(path), "--window", "60", "--slots", "3"]), 2)

    def test_rounds_convert_to_minutes(self):
        self.assertEqual(estimates.rounds_estimate(5, 1.5)["estimate"], 22.5)

    def test_recent_drops_old_items(self):
        old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
        new = datetime.now(timezone.utc).isoformat()
        items = [{"at": old}, {"at": new}]
        self.assertEqual(estimates.recent(items, 180), [{"at": new}])

    def test_report_counts_within_a_quarter_and_minutes_by_kind(self):
        items = [
            {"kind": "fix", "estimate": 10, "actual": 9},
            {"kind": "feature", "estimate": 40, "actual": 10},
        ]
        r = estimates.report(items)
        self.assertEqual((r["within_25_percent"], r["estimate_over_actual"]), (1, 2.63))
        self.assertEqual(list(r["minutes_by_kind"]), ["feature", "fix"])

    def test_report_counts_enablers_with_the_features_they_serve(self):
        items = [
            {"kind": "feature", "estimate": 10, "actual": 10},
            {"kind": "fix", "estimate": 5, "actual": 5, "serves": "f1"},
            {"kind": "fix", "estimate": 5, "actual": 5, "serves": ""},
        ]
        self.assertEqual(estimates.report(items)["features_with_enablers_share"], 0.75)

    def test_command_line_start_end_and_estimate(self):
        estimates.main(["start", "--id", "x", "--kind", "check", "--estimate", "4", "--method", "history"])
        self.assertEqual(estimates.main(["end", "--id", "x"]), 0)
        self.assertEqual(estimates.main(["end", "--id", "missing"]), 1)
        lines = [json.loads(line) for line in Path(os.environ["ESTIMATES_LOG"]).read_text().splitlines()]
        self.assertEqual([r["event"] for r in lines], ["start", "end", "end"])
        self.assertEqual(lines[0]["method"], "history")

    def test_command_line_start_prints_a_confirmation(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            estimates.main(["start", "--id", "x", "--kind", "check", "--estimate", "4", "--method", "history"])
        printed = json.loads(out.getvalue())
        self.assertEqual({k: printed[k] for k in ("id", "kind", "estimate", "method")}, {"id": "x", "kind": "check", "estimate": 4.0, "method": "history"})
        self.assertIn("started", printed)

    def test_start_records_the_branch_and_the_main_checkouts_folder_and_nothing_outside_git(self):
        git = lambda cwd, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True, stdin=subprocess.DEVNULL)
        root = Path(self.dir.name).resolve()
        main = root / "main"
        git(root, "init", "-q", "-b", "main", str(main))
        git(main, "commit", "-q", "--allow-empty", "-m", "start")
        git(main, "worktree", "add", "-q", "-b", "lane", str(root / "lane"))
        git(main, "checkout", "-q", "--detach")
        outside = root / "plain"
        outside.mkdir()
        for folder, i in ((root / "lane", "in-lane"), (main, "detached"), (outside, "outside")):
            with contextlib.chdir(folder), contextlib.redirect_stdout(io.StringIO()):
                estimates.main(["start", "--id", i, "--kind", "fix", "--estimate", "4", "--method", "rounds"])
        places = [{k: r.get(k) for k in ("branch", "repo")} for r in estimates.read()]
        self.assertEqual(places, [{"branch": "lane", "repo": str(main)}, {"branch": None, "repo": str(main)}, {"branch": None, "repo": None}])

    def test_command_line_refuses_a_plan_item_without_a_method(self):
        plan = Path(self.dir.name) / "plan.json"
        plan.write_text(json.dumps([{"id": "a", "kind": "fix", "estimate": 5}]))
        self.assertEqual(estimates.main(["forecast", "--plan", str(plan), "--window", "60"]), 2)
        self.assertEqual(estimates.main(["estimate"]), 2)


class RunGuardTest(Isolated):
    def setUp(self):
        super().setUp()
        self.at = datetime(2026, 10, 26, 2, 0, tzinfo=timezone.utc)
        self.run = {"run": "night", "until": (self.at + timedelta(hours=4)).isoformat(), "session": "chat-1", "planned": ["a", "b"]}
        self.chat = {"sessionId": "chat-1"}

    def test_blocks_the_turn_end_while_planned_items_are_open_before_the_stop_time(self):
        reason, run = estimates.guard_decision(self.run, [{"event": "end", "id": "a"}], self.at, self.chat)
        self.assertIn("1 planned items are not done (next: b)", reason)
        self.assertIn("put any question that blocks nothing in the session memory", reason)
        self.assertEqual(run["blocks"], 1)

    def test_lets_the_turn_end_when_unarmed_blocked_past_the_stop_time_or_done(self):
        records = [{"event": "end", "id": "a"}, {"event": "done", "id": "b"}]
        self.assertIsNone(estimates.guard_decision(None, [], self.at)[0])
        self.assertIsNone(estimates.guard_decision({**self.run, "blocked": "needs a secret"}, [], self.at)[0])
        self.assertIsNone(estimates.guard_decision(self.run, [], self.at + timedelta(hours=4))[0])
        self.assertIsNone(estimates.guard_decision(self.run, records, self.at)[0])
        self.assertIsNone(estimates.guard_decision(self.run, [{"event": "end", "id": "a"}, {"event": "drop", "id": "b"}], self.at, self.chat)[0])

    def test_gives_up_after_three_refusals_with_no_progress_and_counts_again_after_progress(self):
        run, reasons = self.run, []
        for _ in range(4):
            reason, run = estimates.guard_decision(run, [{"event": "start", "id": "a"}], self.at, self.chat)
            reasons.append(reason is not None)
        self.assertEqual(reasons, [True, True, True, False])
        reason, run = estimates.guard_decision(run, [{"event": "start", "id": "a"}, {"event": "end", "id": "a"}], self.at, self.chat)
        self.assertIsNotNone(reason)
        self.assertEqual(run["blocks"], 1)

    def test_holds_only_the_armed_session_never_another_agent_that_loads_the_same_hook(self):
        transcript = {"transcript_path": "/x/transcripts/chat-1.jsonl"}
        self.assertIsNotNone(estimates.guard_decision(self.run, [], self.at, transcript)[0])
        self.assertIsNone(estimates.guard_decision(self.run, [], self.at, {"sessionId": "sdk-session-9"})[0])
        self.assertIsNone(estimates.guard_decision(self.run, [], self.at, {})[0])

    def test_lets_a_worker_of_the_armed_chat_end_its_turn(self):
        parent_log = f"/x/session-state/{self.run['session']}/events.jsonl"
        worker = {"sessionId": "worker-7", "transcriptPath": parent_log, "agentId": "worker-7"}
        self.assertIsNone(estimates.guard_decision(self.run, [], self.at, worker)[0])
        self.assertIsNone(estimates.guard_decision(self.run, [], self.at, {"sessionId": "worker-7", "transcriptPath": parent_log})[0])
        chat = {"sessionId": self.run["session"], "transcriptPath": parent_log}
        self.assertIsNotNone(estimates.guard_decision(self.run, [], self.at, chat)[0])

    def test_a_clock_stop_time_is_its_next_occurrence(self):
        late = datetime(2026, 10, 25, 23, 0, tzinfo=timezone.utc)
        self.assertEqual(estimates.until_time("06:02", late), datetime(2026, 10, 26, 6, 2, tzinfo=timezone.utc))
        self.assertEqual(estimates.until_time("23:30", late), datetime(2026, 10, 25, 23, 30, tzinfo=timezone.utc))

    def test_command_line_arms_blocks_restarts_and_disarms(self):
        self.cli_chat("chat-1")
        plan = Path(self.dir.name) / "plan.json"
        plan.write_text(json.dumps([{"id": "a"}, {"id": "b"}]))
        estimates.main(["arm", "--run", "night", "--until", (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(), "--session", "chat-1", "--plan", str(plan)])
        self.assertEqual(estimates.guard(self.chat)["hookSpecificOutput"]["decision"], "block")
        estimates.main(["block", "--reason", "waits on a sign-in only the owner can do"])
        self.assertIsNone(estimates.guard(self.chat))
        estimates.main(["start", "--id", "a", "--kind", "fix", "--estimate", "4", "--method", "history"])
        self.assertNotIn("blocked", estimates.load_run())
        self.assertEqual(estimates.guard(self.chat)["decision"], "block")
        estimates.main(["disarm"])
        self.assertIsNone(estimates.guard(self.chat))
        self.assertEqual(estimates.main(["block", "--reason", "x"]), 1)

    def test_a_broken_run_file_never_traps_the_agent(self):
        Path(os.environ["ESTIMATES_RUN"]).write_text("{not json")
        output = estimates.guard()
        self.assertNotIn("decision", output)
        self.assertIn("Run guard: not checked", output["systemMessage"])

    def arm(self, session, run="night"):
        self.cli_chat(session)
        plan = Path(self.dir.name) / "plan.json"
        plan.write_text(json.dumps([{"id": "a"}, {"id": "b"}]))
        until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with contextlib.redirect_stdout(io.StringIO()):
            return estimates.main(["arm", "--run", run, "--until", until, "--session", session, "--plan", str(plan)])

    def old_file(self, session):
        until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        Path(os.environ["ESTIMATES_RUN"]).write_text(json.dumps({"run": "perf", "until": until, "session": session, "planned": ["x"]}))

    def reason(self, session):
        output = estimates.guard({"sessionId": session})
        return output and output["reason"]

    def test_two_chats_armed_at_once_are_each_held_by_their_own_run_only(self):
        self.arm("chat-1", "night")
        self.arm("chat-2", "day")
        self.assertIn("Run night", self.reason("chat-1"))
        self.assertIn("Run day", self.reason("chat-2"))
        self.assertIsNone(estimates.guard({"sessionId": "sdk-9"}))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(estimates.main(["block", "--reason", "x"]), 2)
            self.assertEqual(estimates.main(["disarm"]), 2)
        self.assertIn("pass --session with one of: chat-1, chat-2", err.getvalue())
        estimates.main(["block", "--reason", "waits on the owner", "--session", "chat-2"])
        self.assertIsNone(self.reason("chat-2"))
        self.assertIn("Run night", self.reason("chat-1"))
        self.assertEqual(estimates.main(["disarm", "--session", "chat-1"]), 0)
        self.assertIsNone(self.reason("chat-1"))
        self.assertEqual(estimates.load_run("chat-2")["blocked"], "waits on the owner")

    def test_the_single_file_of_old_still_holds_its_chat_and_bare_commands_act_on_it_alone(self):
        self.old_file("old-chat")
        self.arm("chat-1")
        self.assertIn("Run perf", self.reason("old-chat"))
        estimates.main(["block", "--reason", "x"])
        self.assertIsNone(self.reason("old-chat"))
        self.assertIn("Run night", self.reason("chat-1"))
        estimates.main(["block", "--reason", "y", "--session", "chat-1"])
        estimates.main(["start", "--id", "x", "--kind", "fix", "--estimate", "4", "--method", "history", "--run", "perf"])
        self.assertIn("Run perf", self.reason("old-chat"))
        self.assertIsNone(self.reason("chat-1"))
        estimates.main(["disarm"])
        self.assertFalse(Path(os.environ["ESTIMATES_RUN"]).exists())
        self.assertEqual(estimates.load_run("chat-1")["blocked"], "y")

    def test_arming_the_chat_the_old_file_holds_moves_its_run_to_its_own_file(self):
        self.old_file("chat-1")
        self.arm("chat-1")
        self.assertFalse(Path(os.environ["ESTIMATES_RUN"]).exists())
        self.assertTrue(estimates.session_file("chat-1").exists())
        self.assertIn("Run night", self.reason("chat-1"))

    def test_arm_refuses_an_empty_id_an_id_no_hook_names_and_a_shell_with_no_chat(self):
        until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(estimates.main(["arm", "--run", "r", "--until", until, "--session", ""]), 2)
            self.assertEqual(estimates.main(["arm", "--run", "r", "--until", until, "--session", "no-such-chat"]), 2)
            self.assertEqual(estimates.main(["arm", "--run", "r", "--until", until]), 2)
            self.assertEqual(estimates.main(["start", "--id", "x", "--kind", "fix", "--estimate", "4", "--method", "history", "--session", " "]), 2)
        self.assertIn("--session is empty", err.getvalue())
        self.assertIn("no chat log for no-such-chat", err.getvalue())
        self.assertIn("no chat id", err.getvalue())
        self.assertEqual(estimates.armed(), ([], []))
        self.assertEqual(estimates.read(), [])

    def test_an_amc_chat_id_or_this_shells_chat_arms_the_id_its_stop_hook_names(self):
        self.cli_chat("cli-7")
        self.amc_chat("amc-7", "cli-7")
        self.arm("amc-7")
        self.assertIn("Run night", self.reason("cli-7"))
        self.assertFalse(estimates.session_file("amc-7").exists())
        os.environ["COPILOT_AGENT_SESSION_ID"] = "cli-8"
        self.cli_chat("cli-8")
        until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with contextlib.redirect_stdout(io.StringIO()):
            estimates.main(["arm", "--run", "day", "--until", until])
        self.assertIn("Run day", self.reason("cli-8"))
        estimates.main(["disarm"])
        self.assertIsNone(self.reason("cli-8"))
        self.assertIn("Run night", self.reason("cli-7"))

    def test_arming_deletes_runs_whose_stop_time_has_passed(self):
        self.arm("chat-1")
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        estimates.save_run(estimates.session_file("old"), {"run": "gone", "until": past, "session": "old"})
        estimates.save_run(estimates.session_file("blocked-old"), {"run": "gone", "until": past, "session": "blocked-old", "blocked": "x"})
        self.arm("chat-2")
        self.assertEqual(sorted(p.name for p, _ in estimates.armed()[0]), ["chat-1.json", "chat-2.json"])

    def test_another_chats_broken_file_never_frees_this_chat(self):
        self.arm("chat-1")
        (estimates.runs_dir() / "chat-2.json").write_text("{not json")
        self.assertIn("Run night", self.reason("chat-1"))
        self.assertIn("chat-2.json", estimates.guard({"sessionId": "sdk-9"})["systemMessage"])


class ThroughputTest(Isolated):
    today = datetime(2026, 11, 1).date()

    def done(self, days_ago, kind="feature", imported=False):
        at = datetime.combine(self.today - timedelta(days=days_ago), datetime.min.time()).replace(hour=12).astimezone()
        return {"event": "done", "id": f"x{days_ago}", "kind": kind, "actual": 5.0, "at": at.isoformat()} | ({"imported": True} if imported else {})

    def test_days_with_none_count_as_zero_from_the_first_logged_day_and_today_is_left_out(self):
        items = [self.done(5), self.done(5), self.done(3), self.done(0)]
        self.assertEqual(estimates.daily_counts(items, 28, self.today), [2, 0, 1, 0, 0])
        self.assertEqual(estimates.daily_counts(items, 2, self.today), [0, 0])

    def test_imported_worker_rounds_count_only_when_their_kind_is_asked_for(self):
        items = [self.done(2), self.done(1, "worker-build", imported=True)]
        self.assertEqual(estimates.daily_counts(items, 28, self.today), [1, 0])
        self.assertEqual(estimates.daily_counts(items, 28, self.today, ["worker-build"]), [1])
        self.assertEqual(estimates.daily_counts([], 28, self.today), [])

    def test_zero_days_lengthen_the_forecast(self):
        steady = estimates.throughput([2], 6, runs=200, seed=1)
        self.assertEqual((steady["days_p50"], steady["days_p95"]), (3, 3))
        gappy = estimates.throughput([2, 0, 0, 0], 6, runs=500, seed=1)
        self.assertGreater(gappy["days_p50"], steady["days_p50"])
        self.assertGreaterEqual(gappy["days_p95"], gappy["days_p85"])
        self.assertEqual((gappy["zero_days"], gappy["finished_in_history"], gappy["guess"]), (3, 2, True))

    def test_no_finished_item_in_the_window_is_refused_not_looped(self):
        with self.assertRaises(ValueError):
            estimates.throughput([0, 0, 0], 1)
        with self.assertRaises(ValueError):
            estimates.throughput([], 1)

    def test_command_line_prints_the_forecast_and_refuses_bad_input(self):
        yesterday = (datetime.now().astimezone() - timedelta(days=1)).isoformat()
        estimates.append({"event": "done", "id": "a", "kind": "feature", "estimate": 5, "actual": 5, "method": "history", "at": yesterday})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(estimates.main(["throughput", "--items", "2", "--seed", "1"]), 0)
        self.assertEqual(json.loads(out.getvalue())["days_p50"], 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(estimates.main(["throughput", "--items", "0"]), 2)
            self.assertEqual(estimates.main(["throughput", "--items", "2", "--kind", "review"]), 2)


class InterestTest(Isolated):
    t0 = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)

    def check(self, start, length, lane, passed, merge=False, **levels):
        return {"started": (self.t0 + timedelta(minutes=start)).isoformat(), "at": (self.t0 + timedelta(minutes=start + length)).isoformat(),
                "repo": "/r", "lane": lane, "passed": passed, "merge": merge, "levels": levels}

    def level(self, files, failed=(), flaky=()):
        return {"complete": True, "files": files, "failed": [{"file": f, "title": t} for f, t in failed], "flaky": [{"file": f, "title": t} for f, t in flaky], "errors": 0}

    def setUp(self):
        super().setUp()
        self.checks = [
            self.check(0, 10, "features", False, merge=True, unit=self.level(["a.test.ts", "b.test.ts"], failed=[("a.test.ts", "x")])),
            self.check(15, 5, "other", True, unit=self.level(["a.test.ts"])),
            self.check(30, 10, "features", True, unit=self.level(["a.test.ts"], flaky=[("a.test.ts", "x")]), **{"quarantine:unit": self.level(["a.test.ts"], failed=[("a.test.ts", "x")])}),
            {"at": (self.t0 + timedelta(minutes=50)).isoformat(), "repo": "/r", "lane": "features", "passed": True, "levels": {"unit": self.level(["b.test.ts"], flaky=[("b.test.ts", "y; z")])}},
        ]
        self.items = [
            {"id": "hit", "repo": "/r", "branch": "features", "started": (self.t0 - timedelta(minutes=5)).isoformat(), "at": (self.t0 + timedelta(minutes=20)).isoformat()},
            {"id": "other-lane", "repo": "/r", "branch": "other", "started": self.t0.isoformat(), "at": (self.t0 + timedelta(minutes=20)).isoformat()},
            {"id": "ended-before", "repo": "/r", "branch": "features", "started": (self.t0 - timedelta(minutes=30)).isoformat(), "at": (self.t0 - timedelta(minutes=1)).isoformat()},
        ]
        self.register = "\n".join([
            "| Id | Scenario | Status |",
            "| TD-1 | flaky [tests: a.test.ts > x; b.test.ts > y; z; c.test.ts > never] | open |",
            "| TD-2 | closed one [tests: a.test.ts > x] | closed |",
        ])

    def test_measures_runs_failures_retries_check_length_wait_merge_share_and_items_blocked(self):
        at = self.t0 + timedelta(minutes=10, days=7)
        result = estimates.interest(self.checks, self.items, estimates.debt_tests(self.register), 28, at)
        self.assertEqual((result["checks"], result["weeks"]), (4, 1.0))
        x = next(t for t in result["tests"] if t["test"] == "a.test.ts > x")
        self.assertEqual((x["level"], x["ran"], x["failed"], x["flaky"]), ("unit", 3, 1, 1))
        self.assertEqual((x["checks_a_week"], x["p_fail"], x["p_retry"], x["merge_share"]), (3.0, 0.333, 0.333, 1.0))
        self.assertEqual((x["t_rerun"], x["t_block"], x["items_blocked"], x["debt_rows"]), (10, 30.0, ["hit"], ["TD-1"]))
        self.assertEqual(x["judged"], ["a", "c_retry", "t_diag", "t_owner", "w"])
        self.assertEqual(x["interest"], round(3 * ((10 + 10 + 0.1 * 10 * 5 + 30) / 3 + 1 / 3), 1))
        y = next(t for t in result["tests"] if t["test"] == "b.test.ts > y; z")
        self.assertEqual((y["ran"], y["t_rerun"], y["debt_rows"], y["judged"]), (2, 10, ["TD-1"], ["a", "c_retry", "merge_share", "t_block", "t_diag", "t_owner", "w"]))
        self.assertEqual(y["interest"], 1.0)
        self.assertEqual(result["tests"][0]["test"], "a.test.ts > x")
        self.assertEqual(result["rows"], [{"row": "TD-1", "tests": 3, "tests_seen": 2, "items_blocked": ["hit"], "interest": round(x["interest"] + 1.0, 1)}])

    def test_a_judged_input_can_be_replaced_and_no_check_gives_no_rows_of_tests(self):
        at = self.t0 + timedelta(minutes=10, days=7)
        base = estimates.interest(self.checks, [], {}, 28, at)["tests"][0]["interest"]
        raised = estimates.interest(self.checks, [], {}, 28, at, {"t_diag": 40.0})["tests"][0]["interest"]
        self.assertEqual(round(raised - base, 1), 30.0)
        self.checks[0]["merge"] = False
        outside = estimates.interest(self.checks, [], {}, 28, at)["tests"][0]
        self.assertEqual((outside["merge_share"], round(base - outside["interest"], 1)), (0.0, 30.0))
        del self.checks[0]["merge"]
        unrecorded = estimates.interest(self.checks, [], {}, 28, at)["tests"][0]
        self.assertEqual(("merge_share" in unrecorded, "merge_share" in unrecorded["judged"], round(base - unrecorded["interest"], 1)), (False, True, 15.0))
        empty = estimates.interest([], [], estimates.debt_tests(self.register), 14, at)
        self.assertEqual((empty["tests"], empty["weeks"], empty["rows"][0]["interest"]), ([], 2.0, 0.0))

    def test_command_line_reads_the_log_and_register_and_refuses_bad_input(self):
        checks = Path(self.dir.name) / "checks.jsonl"
        checks.write_text("\n".join(json.dumps(c) for c in self.checks) + "\nnot json\n")
        register = Path(self.dir.name) / "debt.md"
        register.write_text(self.register)
        out = io.StringIO()
        with mock.patch.object(estimates, "now", return_value=self.t0 + timedelta(days=7)), contextlib.redirect_stdout(out):
            self.assertEqual(estimates.main(["interest", "--checks", str(checks), "--debt", str(register), "--judge", "w=2"]), 0)
        result = json.loads(out.getvalue())
        self.assertEqual((result["checks"], result["judged"]["w"], result["rows"][0]["row"]), (4, 2.0, "TD-1"))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(estimates.main(["interest", "--checks", str(checks), "--judge", "nope=1"]), 2)
            self.assertEqual(estimates.main(["interest", "--checks", str(checks), "--judge", "w=x"]), 2)
            self.assertEqual(estimates.main(["interest", "--checks", str(Path(self.dir.name) / "missing.jsonl")]), 2)


if __name__ == "__main__":
    unittest.main()
