import importlib.util
import json
import os
import tempfile
import unittest

RUNS = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False).name
os.environ["CHECK_RUNS"] = RUNS

spec = importlib.util.spec_from_file_location("pre_tool_use", os.path.join(os.path.dirname(__file__), "pre-tool-use.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def terminal(command):
    return hook.decide({"toolName": "run_in_terminal", "toolArgs": {"command": command}})


def runs():
    with open(RUNS) as f:
        return [json.loads(line) for line in f if line.strip()]


class PreToolUseTest(unittest.TestCase):
    def setUp(self):
        os.environ["CHECK_RUNS"] = RUNS
        open(RUNS, "w").close()

    def test_each_question_call_leaves_a_run_record_per_question_check(self):
        form = {"tool_name": "AskUserQuestion", "tool_input": {"message": "Pick one", "requestedSchema": {"properties": {}}}}
        hook.decide(form)
        self.assertEqual([(r["check"], r["outcome"], r["tool"], r["shape"]) for r in runs()],
                         [("plain-questions", "pass", "AskUserQuestion", ["message", "requestedSchema"]),
                          ("question-rules", "deny", "AskUserQuestion", ["message", "requestedSchema"])])
        terminal("ls")
        self.assertEqual(len(runs()), 2)

    def test_a_check_that_crashes_is_recorded_not_silent(self):
        broken = type("Broken", (), {"decide": staticmethod(lambda event: 1 / 0)})
        saved = hook.CHECKS[2]
        hook.CHECKS[2] = broken
        try:
            terminal("ls")
        finally:
            hook.CHECKS[2] = saved
        self.assertEqual([(r["check"], r["outcome"]) for r in runs()], [("gated-steps", "error")])

    def test_a_check_that_fails_to_import_does_not_stop_the_others(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "boom.py"), "w") as f:
                f.write("raise RuntimeError('boom')\n")
            with open(os.path.join(folder, "fine.py"), "w") as f:
                f.write("def decide(event):\n    return {}\n")
            saved = hook.HERE
            hook.HERE = folder
            try:
                loaded = hook.load_all(("boom", "fine"))
            finally:
                hook.HERE = saved
        self.assertIsNone(loaded[0])
        self.assertEqual(loaded[1].decide({}), {})
        self.assertEqual([(r["check"], r["outcome"]) for r in runs()], [("boom", "error")])
        saved = hook.CHECKS[2]
        hook.CHECKS[2] = None
        try:
            self.assertEqual(terminal("git commit --no-verify -m x").get("permissionDecision"), "deny")
        finally:
            hook.CHECKS[2] = saved

    def test_refuses_a_question_with_code_formatting(self):
        out = hook.decide({"toolName": "vscode_askQuestions", "toolArgs": {"questions": [{"question": "Run `npm test`?"}]}})
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertIn("Plain words", out["permissionDecisionReason"])

    def test_refuses_a_gated_step_after_a_semicolon(self):
        out = terminal("make build; git commit -m x")
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertIn("Gated step", out["permissionDecisionReason"])

    def test_refuses_skipping_git_checks(self):
        out = terminal("git commit --no-verify -m x")
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertIn("Skipping checks", out["permissionDecisionReason"])

    def test_refuses_export_and_detaching(self):
        self.assertIn("Exporting", terminal("export A=1 && make")["permissionDecisionReason"])
        self.assertIn("Detaching", terminal("nohup make > log 2>&1 &")["permissionDecisionReason"])

    def test_rewrites_npx_so_it_cannot_install(self):
        out = terminal("npx tsc --noEmit")
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["command"], "env npm_config_yes=false npx tsc --noEmit")

    def test_a_refusal_wins_over_a_rewrite(self):
        out = terminal("npx vitest run | tail -3 && git commit -m x")
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertNotIn("updatedInput", out.get("hookSpecificOutput", {}))

    def test_lets_other_calls_through(self):
        self.assertEqual(terminal("ls -la"), {})
        self.assertEqual(hook.decide({"toolName": "read_file", "toolArgs": {"filePath": "/tmp/x"}}), {})


if __name__ == "__main__":
    unittest.main()
