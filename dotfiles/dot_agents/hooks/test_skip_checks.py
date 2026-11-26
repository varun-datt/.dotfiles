import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("skip_checks", os.path.join(os.path.dirname(__file__), "skip-checks.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def run(command, vscode=False):
    if vscode:
        return hook.decide({"tool_name": "run_in_terminal", "tool_input": {"command": command}})
    return hook.decide({"toolName": "bash", "toolArgs": json.dumps({"command": command})})


def denied(command):
    return run(command).get("permissionDecision") == "deny"


class SkipChecksTest(unittest.TestCase):
    def test_refuses_skipping_hooks_on_commit_merge_and_push(self):
        for command in ("git commit --no-verify -m x", "git commit -n -m x", "git commit -anm x",
                        "git commit -m x -n", "git push --no-verify origin main", "git merge --no-verify topic",
                        "cd repo && git -C sub commit --no-verify -m x", "bash -c 'git commit --no-verify -m x'",
                        "zsh -c \"cd x && git commit -n -m y\"", "eval git commit --no-verify -m x",
                        "rtk git commit --no-verify -m x", "rtk -v git push --no-verify", "rtk err git commit -n -m x"):
            self.assertTrue(denied(command), command)
        self.assertEqual(run("git commit -n -m x", vscode=True)["permissionDecision"], "deny")

    def test_refuses_switching_hooks_off_through_config(self):
        for command in ("git -c core.hooksPath=/dev/null commit -m x", "git -c core.hookspath= commit -m x",
                        "git -c hook.knowledge-home.enabled=false commit -m x", "git -C r -c hook.amc-push.enabled=no push",
                        "git config core.hooksPath /dev/null", "git config --unset core.hooksPath",
                        "git config --global hook.knowledge-home.enabled false", "git config set hook.x.enabled off",
                        "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/dev/null'\" git commit -m x",
                        "git --config-env=core.hooksPath=EMPTY commit -m x"):
            self.assertTrue(denied(command), command)

    def test_refuses_hook_manager_switches_on_git_steps(self):
        for command in ("HUSKY=0 git commit -m x", "LEFTHOOK=0 git push", "SKIP=lint git commit -m x",
                        "env HUSKY=0 git commit -m x"):
            self.assertTrue(denied(command), command)

    def test_allows_ordinary_commands_that_look_alike(self):
        for command in ("git commit -m x", "git commit -m '-n is a flag'", "git commit -mn", "git commit -F msg -a",
                        "git add -n .", "git clean -n", "git log -- --no-verify", "grep -rn -- --no-verify docs",
                        "echo 'git commit --no-verify'", "git config core.hooksPath .githooks",
                        "git config --get core.hooksPath", "git config hook.knowledge-home.enabled true",
                        "SKIP=1 npm test", "HUSKY=0 npm install", "git -c color.ui=never log"):
            self.assertEqual(run(command), {}, command)

    def test_refuses_apple_git_for_steps_that_run_hooks(self):
        with mock.patch.object(hook.sys, "platform", "darwin"), \
                mock.patch.object(hook.os.path, "exists", lambda p: p == "/opt/homebrew/bin/git"):
            out = run("/usr/bin/git commit -m x")
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("/opt/homebrew/bin/git commit", out["permissionDecisionReason"])
            self.assertTrue(denied("/usr/bin/git -C repo push origin main"))
            self.assertTrue(denied("/Library/Developer/CommandLineTools/usr/bin/git merge topic"))
            self.assertEqual(run("/usr/bin/git status"), {})
            self.assertEqual(run("/usr/bin/git log --oneline"), {})
            self.assertEqual(run("/opt/homebrew/bin/git commit -m x"), {})

    def test_apple_git_passes_where_no_newer_git_or_not_a_mac(self):
        with mock.patch.object(hook.sys, "platform", "darwin"), mock.patch.object(hook.os.path, "exists", lambda p: False):
            self.assertEqual(run("/usr/bin/git commit -m x"), {})
        with mock.patch.object(hook.sys, "platform", "linux"):
            self.assertEqual(run("/usr/bin/git commit -m x"), {})

    def test_ignores_other_tools(self):
        self.assertEqual(hook.decide({"toolName": "create", "toolArgs": {"path": "x", "file_text": "git commit -n"}}), {})


if __name__ == "__main__":
    unittest.main()
