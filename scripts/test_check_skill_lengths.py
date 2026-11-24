import os, sys, tempfile, unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_skill_lengths as csl  # noqa: E402


class SkillLengths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def skill(self, folder, front):
        path = os.path.join(self.tmp.name, "skills", folder, "SKILL.md")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"---\n{front}---\n\n# Body\n")

    def test_reads_plain_quoted_and_block_values(self):
        meta = csl.front_matter('---\nname: a\ndescription: "say \\"hi\\""\nother: |\n  one\n  two\n---\n')
        self.assertEqual(meta, {"name": "a", "description": 'say "hi"', "other": "one two"})

    def test_passes_at_the_limits(self):
        self.skill("ok", f"name: {'n' * 64}\ndescription: {'d' * 1024}\n")
        self.assertEqual(csl.problems(self.tmp.name), [])

    def test_fails_a_long_name_or_description(self):
        self.skill("long", f"name: {'n' * 65}\ndescription: >\n  {'d' * 1000}\n  {'d' * 30}\n")
        self.assertEqual(csl.problems(self.tmp.name), [
            "skills/long/SKILL.md: name is 65 characters, over 64",
            "skills/long/SKILL.md: description is 1031 characters, over 1024",
        ])


if __name__ == "__main__":
    unittest.main()
