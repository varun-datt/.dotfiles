import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import knowledge_home as kh  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge_home.py")


def git(where, *args, env=None):
    env = env or {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
    return subprocess.run(["git", "-C", where, *args], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)


def init(path):
    os.makedirs(path, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@t")
    git(path, "config", "user.name", "t")
    git(path, "config", "commit.gpgsign", "false")


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class KnowledgeHomeTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.kb = os.path.join(self.root, "kb")
        self.covered = os.path.join(self.root, "personal")
        self.repo = os.path.join(self.covered, "app")
        self.loose = os.path.join(self.root, "loose")
        init(self.kb)
        write(os.path.join(self.kb, "AGENTS.md"), "Layout: knowledge (PARA).\n")
        write(os.path.join(self.kb, ".amc", "covers.json"), json.dumps({"folders": [self.covered]}))
        init(self.repo)
        write(os.path.join(self.repo, "src", "main.py"), "x = 1\n")
        write(os.path.join(self.repo, "docs", "gotchas.md"), "# Gotchas\n\n- `src/main.py` sets x.\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "start")
        init(self.loose)
        sources = os.path.join(self.root, "sources.json")
        write(sources, json.dumps({"sources": [{"name": "kb", "root": self.kb}, {"name": "app", "root": self.repo}]}))
        os.environ["KB_SOURCES"] = sources
        self.addCleanup(os.environ.pop, "KB_SOURCES", None)

    def stage(self, repo, rel, text):
        write(os.path.join(repo, rel), text)
        git(repo, "add", "--", rel)

    def problems(self, repo):
        here = os.getcwd()
        os.chdir(repo)
        try:
            return kh.check_staged()
        finally:
            os.chdir(here)

    def test_a_folder_is_tied_by_the_longest_listed_folder_and_a_worktree_by_its_main_checkout(self):
        self.assertEqual(kh.tie(self.repo)["knowledgeBase"], self.kb)
        self.assertIsNone(kh.tie(self.loose))
        tree = os.path.join(self.root, "elsewhere", "app-item")
        git(self.repo, "worktree", "add", "-q", "-b", "item", tree)
        self.assertEqual(kh.tie(os.path.join(tree, "research", "new.md"))["knowledgeBase"], self.kb)
        other = os.path.join(self.root, "kb2")
        write(os.path.join(other, ".amc", "covers.json"), json.dumps({"folders": [self.repo]}))
        sources = json.loads(read(os.environ["KB_SOURCES"]))
        sources["sources"].append({"name": "kb2", "root": other})
        write(os.environ["KB_SOURCES"], json.dumps(sources))
        self.assertEqual(kh.tie(self.repo)["knowledgeBase"], other)

    def test_a_folder_two_knowledge_bases_list_ties_neither(self):
        other = os.path.join(self.root, "kb2")
        write(os.path.join(other, ".amc", "covers.json"), json.dumps({"folders": [self.covered]}))
        sources = json.loads(read(os.environ["KB_SOURCES"]))
        sources["sources"].append({"name": "kb2", "root": other})
        write(os.environ["KB_SOURCES"], json.dumps(sources))
        self.assertIsNone(kh.tie(self.repo))

    def test_refuses_new_research_notes_dated_notes_and_gotchas_files_in_a_covered_repository(self):
        for rel in ("research/2026-11-25-topic.md", "research/probe/run.py", "notes/idea.md", "docs/2026-11-25-what-happened.md",
                    "LEARNINGS.md", "docs/gotchas-more.md"):
            with self.subTest(rel=rel):
                self.stage(self.repo, rel, "text\n")
                found = self.problems(self.repo)
                self.assertEqual(len(found), 1, found)
                self.assertIn(rel, found[0])
                self.assertIn(self.kb, found[0])
                git(self.repo, "rm", "-q", "--cached", "--", rel)

    def test_refuses_a_new_plan_file_but_lets_an_existing_one_change(self):
        for rel in ("backlog/tasks/app-1 - Start.md", "backlog/config.yml", "PLAN.md", "ROADMAP.md"):
            with self.subTest(rel=rel):
                self.stage(self.repo, rel, "text\n")
                found = self.problems(self.repo)
                self.assertEqual(len(found), 1, found)
                self.assertIn("a project's plan lives in a project folder in the tied knowledge base's 10-projects", found[0])
                git(self.repo, "rm", "-q", "--cached", "--", rel)
        self.stage(self.repo, "docs/PLAN.md", "text\n")
        self.assertEqual(self.problems(self.repo), [])
        git(self.repo, "rm", "-q", "--cached", "--", "docs/PLAN.md")
        self.stage(self.repo, "backlog/tasks/app-1 - Start.md", "text\n")
        done = git(self.repo, "commit", "-q", "-m", "plan kept from before the rule")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.stage(self.repo, "backlog/tasks/app-1 - Start.md", "changed\n")
        self.assertEqual(self.problems(self.repo), [])

    def test_keeps_docs_decisions_and_code_in_a_covered_repository(self):
        for rel in ("docs/testing.md", "docs/decisions/2026-11-25-choice.md", "docs/adr/2026-11-25-choice.md", "src/research.py"):
            self.stage(self.repo, rel, "text\n")
        self.assertEqual(self.problems(self.repo), [])

    def test_a_gotchas_line_stays_only_when_it_names_a_file_in_the_repository(self):
        path = os.path.join(self.repo, "docs", "gotchas.md")
        self.stage(self.repo, "docs/gotchas.md", read(path) + "- `src/main.py:1` breaks when x is 2.\n")
        self.assertEqual(self.problems(self.repo), [])
        self.stage(self.repo, "docs/gotchas.md", read(path) + "- The editor's pager drops diff headers.\n")
        found = self.problems(self.repo)
        self.assertEqual(len(found), 1)
        self.assertIn("pager drops", found[0])

    def test_an_uncovered_repository_and_the_knowledge_base_itself_are_left_alone(self):
        self.stage(self.loose, "research/2026-11-25-topic.md", "text\n")
        self.assertEqual(self.problems(self.loose), [])
        inside = os.path.join(self.covered, "kb-inside")
        init(inside)
        write(os.path.join(inside, "AGENTS.md"), "Layout: knowledge (PARA).\n")
        self.stage(inside, "00-inbox/research-x/2026-11-25-note.md", "text\n")
        self.assertEqual(self.problems(inside), [])

    def test_git_runs_it_beside_the_repositorys_own_hook_and_refuses_the_commit(self):
        if git(self.repo, "hook", "run", "--ignore-missing", "pre-commit").returncode:
            self.skipTest("this git has no config-based hooks")
        hooks = os.path.join(self.repo, ".githooks")
        write(os.path.join(hooks, "pre-commit"), "#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
        git(self.repo, "config", "core.hooksPath", ".githooks")
        config = os.path.join(self.root, "gitconfig")
        write(config, f'[hook "knowledge-home"]\n  event = pre-commit\n  command = {sys.executable} -B {SCRIPT} check-staged\n')
        env = {**os.environ, "GIT_CONFIG_GLOBAL": config}
        self.stage(self.repo, "research/2026-11-25-topic.md", "text\n")
        done = git(self.repo, "commit", "-q", "-m", "note", env=env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("tied knowledge base", done.stderr)
        done = git(self.repo, "-c", "hook.knowledge-home.enabled=false", "commit", "-q", "-m", "note", env=env)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
