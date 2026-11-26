import contextlib
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from vault_validator import VaultValidator, main  # noqa: E402

RULES = {
    "note_roots": ["notes"],
    "required_fields": ["title", "type"],
    "types": ["note", "decision"],
    "type_fields": {"decision": ["date"]},
    "dated_types": ["decision"],
}


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class EngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def findings(self, **overrides):
        rules = {**RULES, **overrides}
        return VaultValidator(self.root, rules=rules, today=dt.date(2026, 10, 24)).run()

    def errors(self, **overrides):
        return {(f.rule, f.path) for f in self.findings(**overrides) if f.severity == "error"}

    def test_checks_without_rules_do_not_run(self) -> None:
        write(self.root / "notes/plain.md", "---\ntitle: Plain\ntype: note\n---\n\nText\n")
        self.assertEqual([], self.findings())

    def test_required_fields_and_types_come_from_the_rules(self) -> None:
        write(self.root / "notes/odd.md", "---\ntitle: Odd\ntype: recipe\n---\n")
        write(self.root / "notes/bare.md", "---\ntype: note\n---\n")
        self.assertEqual(
            {("FRONTMATTER_TYPE", "notes/odd.md"), ("FRONTMATTER_REQUIRED", "notes/bare.md")},
            self.errors(),
        )

    def test_month_dates_need_the_rule_and_still_name_the_file(self) -> None:
        write(self.root / "notes/2024-11-old-call.md", "---\ntitle: Old\ntype: decision\ndate: 2024-11\n---\n")
        write(self.root / "notes/misnamed.md", "---\ntitle: Misnamed\ntype: decision\ndate: 2024-11\n---\n")
        self.assertEqual(
            {("FRONTMATTER_DATE", "notes/2024-11-old-call.md"), ("FRONTMATTER_DATE", "notes/misnamed.md")},
            self.errors(),
        )
        self.assertEqual({("DATED_FILENAME", "notes/misnamed.md")}, self.errors(dated_month_ok=True))

    def test_a_summary_older_than_a_note_it_links_is_a_warning(self) -> None:
        summary = "---\ntitle: Hub\ntype: moc\nupdated: 2026-10-01\n---\n\n[[fresh]] [[close]] [[notes/old]]\n"
        write(self.root / "notes/hub.md", summary)
        write(self.root / "notes/fresh.md", "---\ntitle: Fresh\ntype: note\nupdated: 2026-10-20\n---\n")
        write(self.root / "notes/close.md", "---\ntitle: Close\ntype: note\nupdated: 2026-10-05\n---\n")
        write(self.root / "notes/old.md", "---\ntitle: Old\ntype: note\nupdated: 2026-09-01\n---\n")
        rules = {"types": ["note", "moc"], "summaries": {"types": ["moc"], "grace_days": 7}}
        stale = [f for f in self.findings(**rules) if f.rule == "SUMMARY_STALE"]
        self.assertEqual([("warning", "notes/hub.md")], [(f.severity, f.path) for f in stale])
        self.assertIn("1 note(s)", stale[0].message)
        self.assertIn("notes/fresh.md", stale[0].message)
        self.assertEqual([], [f for f in self.findings(types=["note", "moc"]) if f.rule == "SUMMARY_STALE"])
        rules["summaries"]["skip_prefixes"] = ["notes/fresh"]
        self.assertEqual([], [f for f in self.findings(**rules) if f.rule == "SUMMARY_STALE"])

    def plan(self, folder: str, items: dict[str, str], main: str = "") -> None:
        write(self.root / folder / "backlog/config.yml", "project_name: x\n")
        write(self.root / folder / f"{Path(folder).name}.md", f"---\ntitle: X\ntype: project\n{main}---\n")
        for name, status in items.items():
            write(self.root / folder / "backlog" / name, f"---\nid: X\nstatus: {status}\n---\n")

    def plan_errors(self, **settings):
        rules = {"note_roots": [], "plans": settings or {"projects": "10-projects"}}
        return {(f.rule, f.path) for f in VaultValidator(self.root, rules=rules).run() if f.severity == "error"}

    def test_plan_checks_need_the_plans_rule(self) -> None:
        self.plan("10-projects/app/inner", {})
        self.assertEqual(set(), {r for r, _ in self.errors(note_roots=[])})
        self.assertEqual({("NESTED_PLAN", "10-projects/app/inner/backlog/config.yml")}, self.plan_errors())

    def test_an_area_line_must_lead_to_a_folder_with_a_main_note(self) -> None:
        self.plan("10-projects/app-v1", {}, "area: '[[20-areas/app]]'\n")
        self.plan("10-projects/app-v2", {}, "area: [[20-areas/app/]]\n")
        self.plan("10-projects/app-v3", {}, "area: ../outside\n")
        write(self.root / "../outside/outside.md", "x\n")
        write(self.root / "20-areas/app/notes.md", "x\n")
        broken = {path for rule, path in self.plan_errors() if rule == "PROJECT_AREA"}
        self.assertEqual({f"10-projects/app-v{n}/app-v{n}.md" for n in (1, 2, 3)}, broken)
        write(self.root / "20-areas/app/README.md", "x\n")
        self.assertEqual({"10-projects/app-v3/app-v3.md"}, {p for r, p in self.plan_errors() if r == "PROJECT_AREA"})

    def test_an_archived_plan_holds_no_open_items(self) -> None:
        self.plan("40-archive/app-v0", {"tasks/app-1 - Done.md": "Done", "tasks/app-2 - Open.md": "To Do",
                                        "completed/app-3 - Old.md": "Done"})
        self.plan("40-archive/old/app-v00", {"tasks/app-9 - Open.md": "To Do"})
        found = [f for f in VaultValidator(self.root, rules={"plans": {"archive": "40-archive"}}).run() if f.rule == "ARCHIVED_OPEN_ITEMS"]
        self.assertEqual([("error", "40-archive/app-v0/backlog/config.yml")], [(f.severity, f.path) for f in found])
        self.assertIn("APP-2 is still open", found[0].message)

    def test_a_products_projects_share_one_item_count(self) -> None:
        area = "area: 20-areas/app\n"
        write(self.root / "20-areas/app/app.md", "x\n")
        self.plan("10-projects/app-v1", {"tasks/app-1 - A.md": "To Do", "completed/app-2 - B.md": "Done"}, area)
        self.plan("10-projects/app-v2", {"tasks/app-2 - C.md": "To Do", "tasks/app-3 - D.md": "To Do"}, area)
        self.plan("40-archive/app-v0", {"archive/tasks/app-3 - E.md": "To Do"}, "repository: ~/code/app\n")
        self.plan("10-projects/other", {"tasks/app-1 - F.md": "To Do"})
        repeated = {p for r, p in self.plan_errors() if r == "REPEATED_ITEM_CODE"}
        self.assertEqual({"10-projects/app-v1/backlog/config.yml", "10-projects/app-v2/backlog/config.yml"}, repeated)
        self.plan("10-projects/app-v3", {"tasks/app-3 - G.md": "To Do"}, "repository: ~/code/app/\n")
        repeated = {p for r, p in self.plan_errors() if r == "REPEATED_ITEM_CODE"}
        self.assertIn("40-archive/app-v0/backlog/config.yml", repeated)
        self.assertIn("10-projects/app-v3/backlog/config.yml", repeated)

    def test_a_project_with_a_plan_has_task_content(self) -> None:
        rules = {"types": ["project"], "type_fields": {"project": ["goal", "due"]}}
        for name in ("planned", "empty"):
            write(self.root / f"notes/{name}/{name}.md", "---\ntitle: X\ntype: project\ngoal: G\ndue: 2027-01-01\n---\n")
        write(self.root / "notes/planned/backlog/config.yml", "project_name: x\n")
        shells = [f.path for f in self.findings(**rules) if f.rule == "PROJECT_SHELL"]
        self.assertEqual(["notes/empty/empty.md"], shells)

    def test_baseline_downgrades_only_the_listed_finding(self) -> None:
        write(self.root / "notes/a.md", "---\ntype: note\n---\n")
        write(self.root / "notes/b.md", "---\ntype: note\n---\n")
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps([{"rule": "FRONTMATTER_REQUIRED", "path": "notes/a.md", "subject": ""}]))
        found = VaultValidator(self.root, rules=RULES, baseline_path=baseline).run()
        self.assertEqual(
            {("notes/a.md", "warning"), ("notes/b.md", "error")},
            {(f.path, f.severity) for f in found if f.rule == "FRONTMATTER_REQUIRED"},
        )

    def test_paths_matching_skip_paths_are_not_notes(self) -> None:
        write(self.root / "notes/app/backlog/tasks/app-1 - Start.md", "---\nid: APP-1\nstatus: To Do\n---\n")
        write(self.root / "notes/app/backlog/completed/deep/app-2 - Done.md", "no front matter\n")
        write(self.root / "notes/app/plan.md", "no front matter\n")
        self.assertEqual(
            {("FRONTMATTER_PARSE", "notes/app/plan.md"),
             ("FRONTMATTER_PARSE", "notes/app/backlog/completed/deep/app-2 - Done.md"),
             ("FRONTMATTER_REQUIRED", "notes/app/backlog/tasks/app-1 - Start.md"),
             ("FRONTMATTER_TYPE", "notes/app/backlog/tasks/app-1 - Start.md")},
            {(rule, path) for rule, path in self.errors() if rule != "FILENAME"},
        )
        self.assertEqual(
            {("FRONTMATTER_PARSE", "notes/app/plan.md")},
            {(rule, path) for rule, path in self.errors(skip_paths=["notes/*/backlog/*"]) if rule != "FILENAME"},
        )

    def test_notes_git_ignores_are_skipped(self) -> None:
        import subprocess

        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        write(self.root / ".gitignore", "notes/tmp/\n")
        write(self.root / "notes/tmp/scratch.md", "no front matter\n")
        write(self.root / "notes/kept.md", "no front matter\n")
        self.assertEqual({("FRONTMATTER_PARSE", "notes/kept.md")}, self.errors())

    def test_command_needs_a_rules_file(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(2, main(["--root", str(self.root)]))
        self.assertIn("no rules file", err.getvalue())
        write(self.root / "vault-validator.json", json.dumps(RULES))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(0, main(["--root", str(self.root)]))
        self.assertIn("0 error(s)", out.getvalue())

    def test_a_required_skill_may_live_in_the_shared_root(self) -> None:
        shared = self.root / "home-skills"
        write(shared / "tend/SKILL.md", "---\nname: tend\ndescription: Shared.\n---\n")
        write(shared / "learning/SKILL.md", "---\nname: learning\ndescription: Shared.\n---\n")
        skills = {"required": ["tend", "learning", "quiz"], "references": {"learning": "METHOD.md"}}
        self.assertEqual(
            {("WORKFLOW_SKILL_MISSING", ".agents/skills/tend/SKILL.md"),
             ("WORKFLOW_SKILL_MISSING", ".agents/skills/learning/SKILL.md"),
             ("WORKFLOW_SKILL_MISSING", ".agents/skills/quiz/SKILL.md")},
            self.errors(skills=skills),
        )
        skills["shared_root"] = str(shared)
        self.assertEqual(
            {("WORKFLOW_SKILL_MISSING", ".agents/skills/quiz/SKILL.md"),
             ("LEARNING_METHOD_MISSING", "home-skills/learning/METHOD.md")},
            self.errors(skills=skills),
        )


if __name__ == "__main__":
    unittest.main()
