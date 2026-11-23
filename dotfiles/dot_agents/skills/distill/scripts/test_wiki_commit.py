import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import wiki_commit  # noqa: E402

VALIDATOR = """import sys
from pathlib import Path
for f in sorted(Path('.').rglob('*.md')):
    if 'BROKEN' in f.read_text():
        print(f'ERROR   FRONTMATTER_PARSE                {f.as_posix()}:1 — broken')
print('Vault validation: done')
"""


def git(root, *a):
    return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, check=True).stdout


class WikiCommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "vault_validator.py").write_text(VALIDATOR)
        (self.root / "00-inbox").mkdir()
        (self.root / "00-inbox" / "old.md").write_text("old\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = wiki_commit.main([*argv, "--root", str(self.root)])
        return rc, out.getvalue() + err.getvalue()

    def status(self):
        return git(self.root, "status", "--porcelain")

    def test_commits_only_the_given_path(self):
        (self.root / "00-inbox" / "mine.md").write_text("mine\n")
        (self.root / "00-inbox" / "theirs.md").write_text("theirs\n")
        (self.root / "00-inbox" / "old.md").write_text("old, edited by another session\n")
        rc, _ = self.run_main("00-inbox/mine.md", "-m", "docs: mine")
        self.assertEqual(rc, 0)
        self.assertIn("00-inbox/mine.md", git(self.root, "show", "--name-only", "--format=", "HEAD"))
        self.assertEqual(self.status(), " M 00-inbox/old.md\n?? 00-inbox/theirs.md\n")

    def test_absolute_path_inside_the_wiki(self):
        (self.root / "00-inbox" / "mine.md").write_text("mine\n")
        rc, _ = self.run_main(str(self.root / "00-inbox" / "mine.md"), "-m", "docs: mine")
        self.assertEqual(rc, 0)
        self.assertEqual(self.status(), "")

    def test_refuses_on_a_validator_error_in_its_paths(self):
        (self.root / "00-inbox" / "mine.md").write_text("BROKEN\n")
        rc, out = self.run_main("00-inbox/mine.md", "-m", "docs: mine")
        self.assertEqual(rc, 1)
        self.assertIn("00-inbox/mine.md:1", out)
        self.assertEqual(self.status(), "?? 00-inbox/mine.md\n")

    def test_ignores_a_validator_error_in_another_file(self):
        (self.root / "00-inbox" / "other.md").write_text("BROKEN\n")
        (self.root / "00-inbox" / "mine.md").write_text("mine\n")
        rc, _ = self.run_main("00-inbox/mine.md", "-m", "docs: mine")
        self.assertEqual(rc, 0)
        self.assertEqual(self.status(), "?? 00-inbox/other.md\n")

    def test_refuses_a_path_outside_the_wiki(self):
        with tempfile.NamedTemporaryFile(suffix=".md") as f:
            rc, out = self.run_main(f.name, "-m", "docs: x")
        self.assertEqual(rc, 2)
        self.assertIn("outside", out)

    def test_refuses_a_deleted_note(self):
        (self.root / "00-inbox" / "old.md").unlink()
        rc, out = self.run_main("00-inbox/old.md", "-m", "docs: x")
        self.assertEqual(rc, 2)
        self.assertIn("approval", out)
        self.assertEqual(self.status(), " D 00-inbox/old.md\n")

    def test_nothing_to_commit(self):
        rc, out = self.run_main("00-inbox/old.md", "-m", "docs: x")
        self.assertEqual(rc, 0)
        self.assertIn("nothing to commit", out)


if __name__ == "__main__":
    unittest.main()
