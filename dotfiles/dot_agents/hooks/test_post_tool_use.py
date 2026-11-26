import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "post-tool-use.py")


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class PostToolUseTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        kb = os.path.join(self.root, "kb")
        self.repo = os.path.join(self.root, "app")
        write(os.path.join(kb, ".amc", "covers.json"), json.dumps({"folders": [self.repo]}))
        write(os.path.join(self.root, "sources.json"), json.dumps({"sources": [{"root": kb}]}))
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.env = {**os.environ, "KB_SOURCES": os.path.join(self.root, "sources.json"),
                    "XDG_CACHE_HOME": os.path.join(self.root, "cache"),
                    "CHECK_RUNS": os.path.join(self.root, "runs.jsonl"),
                    "QUESTION_ANSWERS": os.path.join(self.root, "answers.jsonl")}

    def run_hook(self, event):
        done = subprocess.run([sys.executable, "-B", HOOK], input=json.dumps(event), capture_output=True, text=True,
                              env=self.env, check=True)
        return json.loads(done.stdout)

    def test_passes_a_note_to_the_agent_after_a_shell_write(self):
        write(os.path.join(self.repo, "research", "probe.md"), "x")
        out = self.run_hook({"toolName": "bash", "toolArgs": {"command": "echo x > research/probe.md"}, "cwd": self.repo,
                             "toolResult": {"resultType": "success", "textResultForLlm": ""}})
        self.assertIn("research/probe.md", out["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], out["additionalContext"])

    def test_stays_silent_for_other_tools_and_clean_folders(self):
        self.assertEqual(self.run_hook({"toolName": "view", "toolArgs": {"path": "x"}, "cwd": self.repo}), {})
        self.assertEqual(self.run_hook({"toolName": "bash", "toolArgs": {"command": "ls"}, "cwd": self.repo}), {})


if __name__ == "__main__":
    unittest.main()
