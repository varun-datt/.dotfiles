import importlib.util
import json
import os
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("export_detach", os.path.join(os.path.dirname(__file__), "export-detach.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def run(command, tool="bash"):
    if tool == "bash":
        return hook.decide({"toolName": "bash", "toolArgs": json.dumps({"command": command})})
    return hook.decide({"tool_name": tool, "tool_input": {"command": command}})


def denied(command):
    return run(command).get("permissionDecision") == "deny"


class ExportDetachTest(unittest.TestCase):
    def test_refuses_export_at_a_command_position(self):
        for command in ("export FOO=1", "export FOO", "export -x FOO=1", "cd x && export FOO=bar && make",
                        "ls; export A=1 B=2", "true || export PATH=/x:$PATH", "(export A=1; make)",
                        "builtin export A=1", "zsh -c 'export A=1; make'", "eval export A=1",
                        "cat <<EOF > f\nhello\nEOF\nexport A=1"):
            self.assertTrue(denied(command), command)
        out = run("export FOO=1", tool="run_in_terminal")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("FOO=x cmd", out["permissionDecisionReason"])

    def test_allows_export_that_is_not_a_command(self):
        for command in ("export", "export -p", "echo 'export A=1'", "git commit -m \"export A=1\"",
                        "grep -rn 'export ' src", "FOO=1 make", "env FOO=1 make", "rg export src",
                        "cat > env.sh <<'EOF'\nexport A=1\nEOF", "cat <<-EOF > f\n\texport A=1\n\tEOF",
                        "python3 -c 'print(1)' # export A=1", "npm run export"):
            self.assertEqual(run(command), {}, command)

    def test_refuses_detaching(self):
        for command in ("nohup make &", "nohup make > log 2>&1", "make &", "make & ", "make > log 2>&1 &",
                        "make & echo started", "sleep 9 & disown", "disown %1", "timeout 60 nohup make",
                        "env A=1 nohup make", "A=1 nohup make", "(make &)", "bash -c 'make &'",
                        "cmd &> log &"):
            self.assertTrue(denied(command), command)
        out = run("nohup make &")
        self.assertIn("async mode", out["permissionDecisionReason"])
        self.assertIn("Long commands", out["permissionDecisionReason"])

    def test_allows_commands_that_look_alike(self):
        for command in ("make && make test", "make 2>&1 | tail", "make >&2", "make &> log", "make &>> log",
                        "make |& tail", "echo 'a & b'", "git commit -m 'nohup & disown'", "grep -c '&' f",
                        "[[ -f a && -f b ]] && echo ok", "make 2>&- ", "man nohup", "which disown",
                        "cat > run.sh <<'EOF'\nnohup make &\nEOF", "echo x # make &",
                        "rm -f L.exit; (cd /tmp/x && make) > L 2>&1; echo $? > L.exit",
                        "python3 runqueue.py add a --cmd \"nohup zsh -c 'bash review.sh a w' &\""):
            self.assertEqual(run(command), {}, command)

    def test_ignores_other_tools_powershell_and_windows(self):
        self.assertEqual(hook.decide({"toolName": "create", "toolArgs": {"path": "x", "file_text": "export A=1"}}), {})
        self.assertEqual(run("& 'C:\\tools\\app.exe' -x", tool="powershell"), {})
        with mock.patch.object(hook.sys, "platform", "win32"):
            self.assertEqual(run("make &", tool="run_in_terminal"), {})

    def test_unreadable_command_passes(self):
        self.assertEqual(run("echo 'unclosed"), {})


if __name__ == "__main__":
    unittest.main()
