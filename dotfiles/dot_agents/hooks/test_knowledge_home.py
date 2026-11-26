import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("knowledge_home_hook", os.path.join(os.path.dirname(__file__), "knowledge-home.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def denied(out):
    return out.get("permissionDecision") == "deny"


class KnowledgeHomeHookTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        kb = os.path.join(self.root, "kb")
        self.repo = os.path.join(self.root, "personal", "app")
        write(os.path.join(kb, ".amc", "covers.json"), json.dumps({"folders": [os.path.join(self.root, "personal")]}))
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        write(os.path.join(self.repo, "src", "main.py"), "x = 1\n")
        write(os.path.join(self.repo, "docs", "gotchas.md"), "# Gotchas\n")
        sources = os.path.join(self.root, "sources.json")
        write(sources, json.dumps({"sources": [{"name": "kb", "root": kb}]}))
        os.environ["KB_SOURCES"] = sources
        self.addCleanup(os.environ.pop, "KB_SOURCES", None)

    def call(self, tool, args, vscode=False):
        if vscode:
            return hook.decide({"tool_name": tool, "tool_input": args, "cwd": self.repo})
        return hook.decide({"toolName": tool, "toolArgs": json.dumps(args), "cwd": self.repo})

    def test_refuses_creating_research_in_a_covered_repository(self):
        out = self.call("create", {"path": os.path.join(self.repo, "research", "2026-11-25-topic.md"), "file_text": "x"})
        self.assertTrue(denied(out))
        self.assertIn("tied to the knowledge base", out["permissionDecisionReason"])
        self.assertTrue(denied(self.call("create_file", {"filePath": "notes/idea.md", "content": "x"}, vscode=True)))

    def test_allows_code_and_a_gotchas_line_naming_a_file(self):
        self.assertEqual(self.call("create", {"path": os.path.join(self.repo, "src", "research.py"), "file_text": "x"}), {})
        line = {"path": os.path.join(self.repo, "docs", "gotchas.md"), "old_str": "# Gotchas\n",
                "new_str": "# Gotchas\n- `src/main.py` breaks when x is 2.\n"}
        self.assertEqual(self.call("edit", line), {})

    def test_refuses_a_gotchas_line_that_names_no_file(self):
        line = {"path": os.path.join(self.repo, "docs", "gotchas.md"), "old_str": "# Gotchas\n",
                "new_str": "# Gotchas\n- The pager drops diff headers.\n"}
        self.assertTrue(denied(self.call("edit", line)))
        many = {"replacements": [{"filePath": line["path"], "oldString": line["old_str"], "newString": line["new_str"]}]}
        self.assertTrue(denied(self.call("multi_replace_string_in_file", many, vscode=True)))

    def test_refuses_a_patch_that_adds_research(self):
        patch = "*** Begin Patch\n*** Add File: " + os.path.join(self.repo, "research", "probe.md") + "\n+x\n*** End Patch\n"
        self.assertTrue(denied(self.call("apply_patch", {"input": patch}, vscode=True)))

    def test_leaves_uncovered_folders_alone(self):
        self.assertEqual(self.call("create", {"path": os.path.join(self.root, "loose", "research", "x.md"), "file_text": "x"}), {})

    def test_leaves_terminal_commands_to_the_after_check(self):
        self.assertEqual(self.call("bash", {"command": "echo x > research/n.md"}), {})


class KnowledgeHomeAfterTest(KnowledgeHomeHookTest):
    def setUp(self):
        super().setUp()
        os.environ["XDG_CACHE_HOME"] = os.path.join(self.root, "cache")
        self.addCleanup(os.environ.pop, "XDG_CACHE_HOME", None)
        subprocess.run(["git", "-C", self.repo, "add", "."], check=True)
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"],
                       check=True, env={**os.environ, "KB_SOURCES": os.path.join(self.root, "none.json")})

    def after(self, command="true", cwd=None, tool="bash"):
        return hook.after({"toolName": tool, "toolArgs": json.dumps({"command": command}), "cwd": cwd or self.repo})

    def test_names_research_a_shell_command_left_once_per_version(self):
        write(os.path.join(self.repo, "research", "2026-11-25-probe.md"), "x\n")
        note = self.after("cat > research/2026-11-25-probe.md")
        self.assertIn("research/2026-11-25-probe.md", note)
        self.assertIn("tied to the knowledge base", note)
        self.assertIsNone(self.after())
        write(os.path.join(self.repo, "research", "2026-11-25-probe.md"), "x\nmore\n")
        self.assertIn("research/2026-11-25-probe.md", self.after())

    def test_names_staged_notes_and_a_gotchas_line_naming_no_file(self):
        write(os.path.join(self.repo, "notes", "idea.md"), "x")
        subprocess.run(["git", "-C", self.repo, "add", "notes/idea.md"], check=True)
        write(os.path.join(self.repo, "docs", "gotchas.md"), "# Gotchas\n- The pager drops diff headers.\n")
        note = self.after()
        self.assertIn("notes/idea.md", note)
        self.assertIn("docs/gotchas.md", note)

    def test_passes_code_decisions_and_gotchas_naming_a_file(self):
        write(os.path.join(self.repo, "src", "research.py"), "x")
        write(os.path.join(self.repo, "docs", "decisions", "2026-11-25-choice.md"), "x")
        write(os.path.join(self.repo, "docs", "gotchas.md"), "# Gotchas\n- `src/main.py` breaks when x is 2.\n")
        self.assertIsNone(self.after())

    def test_follows_a_cd_into_the_repository_and_skips_others(self):
        write(os.path.join(self.repo, "research", "a.md"), "x")
        outside = os.path.join(self.root, "loose")
        os.makedirs(outside)
        self.assertIsNone(self.after("ls", cwd=outside))
        self.assertIn("research/a.md", self.after(f"cd {self.repo} && echo x > research/a.md", cwd=outside))
        self.assertIsNone(self.after(tool="create"))

if __name__ == "__main__":
    unittest.main()
