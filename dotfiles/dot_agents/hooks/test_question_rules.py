import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load("pre_tool_use", "pre-tool-use.py")
post = load("post_tool_use", "post-tool-use.py")
rules = post.rules.attention_rules.load()

TABLE = "\n\n| Choice | Effect |\n|---|---|\n| a | b |"
SETTLED = "\nNot settled: no ruling covers the branch layout; option 1 merges, option 2 splits."
GOOD = "Ask now: a one-way door nothing settles." + SETTLED + TABLE
LISTED = "Ask now: a visible change inside an approved experience." + SETTLED


def question(message=GOOD, header="q1", options=None):
    return {"header": header, "question": "Which?", "message": message,
            "options": options or [{"label": "1. Keep", "recommended": True}, {"label": "2. Change"}]}


def ask(*questions):
    return hook.decide({"toolName": "vscode_askQuestions", "toolArgs": {"questions": list(questions)}})


def choice(description, title="Choice"):
    return {"type": "string", "title": title, "description": description,
            "enum": ["1. Keep (recommended)", "2. Change"], "default": "1. Keep (recommended)"}


OFF = {"type": "string", "title": "Anything off?", "description": "Optional."}


def form(message=GOOD, fields=None, required=None):
    schema = {"type": "object", "properties": fields or {"choice": choice("")}}
    if required:
        schema["required"] = required
    return {"message": message, "requestedSchema": schema}


def ask_user(args, claude=False):
    if claude:
        return hook.decide({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": args})
    return hook.decide({"toolName": "ask_user", "toolArgs": args})


def reason(out):
    return out.get("permissionDecisionReason", "") if out.get("permissionDecision") == "deny" else ""


def refused(out, text):
    return text in reason(out)


class RulesFileTest(unittest.TestCase):
    def test_every_kind_is_routed_and_ask_kinds_say_what_to_show(self):
        self.assertEqual(len(rules["kinds"]), 14)
        self.assertEqual(len({k["id"] for k in rules["kinds"]}), 14)
        self.assertEqual(len(rules["by_name"]), 15)
        for k in rules["kinds"]:
            self.assertIn(k["route"], rules["routes"], k["id"])
            if k["route"] == "ask":
                self.assertIn("table", k, k["id"])
            if k["route"] == "list":
                self.assertTrue(k.get("review_reasons"), k["id"])


class QuestionRulesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, "answers.jsonl")
        self.env = mock.patch.dict(os.environ, {"QUESTION_LOG": self.log})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_lets_an_ask_now_question_with_its_test_and_table_through(self):
        self.assertEqual(ask(question()), {})

    def test_a_form_with_one_valid_and_one_unworthy_question_is_refused_for_the_second_only(self):
        fields = {"layout": choice("Ask now: a one-way door nothing settles." + SETTLED, "Branch layout"),
                  "colour": choice(LISTED, "Button colour"), "off": OFF}
        out = ask_user(form(TABLE, fields))
        self.assertTrue(refused(out, "Button colour is a visible change"))
        self.assertNotIn("Branch layout", reason(out))
        del fields["colour"]
        self.assertEqual(ask_user(form(TABLE, fields)), {})

    def test_refuses_a_kind_outside_the_list_and_the_old_reason_opening(self):
        for message in ("Ask now: it seems useful." + SETTLED + TABLE,
                        "Ask now: hard to undo. Kind: branch layout." + SETTLED + TABLE):
            self.assertTrue(refused(ask(question(message)), "names a kind that is not in"))

    def test_each_route(self):
        self.assertEqual(ask(question()), {})
        self.assertTrue(refused(ask(question(LISTED + TABLE)), "list it in the final report as not approved"))
        self.assertTrue(refused(ask(question("Ask now: an internal choice." + SETTLED)), "decide it and record it"))
        self.assertTrue(refused(ask(question("Ask now: settled by a record." + SETTLED)), "decide it and record it"))

    def test_none_applies_is_decided_and_recorded_not_reworded(self):
        out = ask(question("Ask now: none applies." + SETTLED + TABLE))
        self.assertTrue(refused(out, "decide it and record it"))
        self.assertNotIn("reword", reason(out).lower())

    def test_a_refusal_points_to_the_rules_file_instead_of_wording_to_copy(self):
        out = ask(question("Which do you want?" + TABLE))
        self.assertTrue(refused(out, "attention-rules.json"))
        self.assertNotIn("Ask now", reason(out))
        self.assertNotIn("Not settled", reason(ask(question("Ask now: a one-way door nothing settles." + TABLE))))

    def test_an_ask_kind_shows_its_own_test(self):
        self.assertTrue(refused(ask(question("Ask now: a one-way door nothing settles." + TABLE)), "does not show"))
        self.assertTrue(refused(ask(question("Ask now: a one-way door nothing settles.\nNot settled: yes." + TABLE)),
                                "does not show"))
        self.assertTrue(refused(ask(question("Ask now: a blocker." + SETTLED)), "does not show"))
        self.assertEqual(ask(question("Ask now: a blocker.\nTried: a rerun, the docs and a search.")), {})

    def test_a_table_only_where_the_kind_needs_one(self):
        self.assertTrue(refused(ask(question("Ask now: a one-way door nothing settles." + SETTLED)), "no table"))
        self.assertEqual(ask(question("Ask now: a fact or intent only the owner knows." + SETTLED)), {})

    def test_refuses_yes_no_confirmations(self):
        self.assertTrue(refused(ask(question(GOOD + "\nDoes this match what you see?")), "yes/no confirmation"))
        options = [{"label": "1. Approve as built", "recommended": True}, {"label": "2. Change something"}]
        self.assertTrue(refused(ask(question(options=options)), "yes/no confirmation"))
        fields = {"ok": {"type": "boolean", "title": "Does that match your understanding?", "default": True}}
        self.assertTrue(refused(ask_user(form(fields=fields)), "yes/no confirmation"))

    def test_the_anything_off_box_passes_only_when_optional(self):
        fields = {"choice": choice(""), "off": OFF}
        self.assertEqual(ask_user(form(fields=fields)), {})
        self.assertTrue(refused(ask_user(form(fields=fields, required=["off"])), "always optional"))

    def test_a_refusal_for_a_missing_or_unknown_kind_or_a_format_slip_says_ask_again_not_decide(self):
        for message in ("Which do you want?" + TABLE, "Ask now: exception to the testing rule." + SETTLED + TABLE,
                        "Ask now: a one-way door nothing settles." + TABLE):
            out = reason(ask(question(message)))
            self.assertIn("ask again", out)
            self.assertNotIn("decide it and record it", out)

    def test_an_anything_off_box_titled_optional_is_still_the_open_box(self):
        off = {"type": "string", "title": "Anything off? (optional)"}
        self.assertEqual(ask_user(form(fields={"choice": choice(""), "off": off})), {})

    def test_setting_aside_a_ruling_is_asked_with_the_ruling_quoted(self):
        kind = "Ask now: setting aside one of the owner's rulings."
        ruling = "\nRuling: docs/testing.md says a flaky browser test is deleted; this one also covers pins."
        self.assertEqual(ask(question(kind + ruling)), {})
        self.assertTrue(refused(ask(question(kind + SETTLED)), "does not show"))

    def test_refuses_several_vs_code_questions_without_a_batch_label(self):
        self.assertTrue(refused(ask(question(header="a"), question(header="b")), "batch N of M"))
        self.assertEqual(ask(question(GOOD + "\nBatch 1 of 2.", header="a"), question(header="b")), {})

    def test_both_event_shapes_and_the_older_form_are_checked(self):
        for claude in (False, True):
            self.assertEqual(ask_user(form(), claude), {})
            self.assertTrue(refused(ask_user(form("Which do you want?" + TABLE), claude), "names no kind"))
        self.assertTrue(refused(ask_user({"question": "Which?", "choices": ["Keep", "Change"]}), "names no kind"))
        self.assertEqual(ask_user({"question": GOOD, "choices": ["Keep (recommended)", "Change"]}), {})

    def test_plain_words_are_still_checked(self):
        self.assertTrue(refused(ask_user(form(GOOD + "\nRun `npm test` first?")), "Plain words"))

    def answer(self, q, selected, free=None, skipped=False):
        event = {"tool_name": "vscode_askQuestions", "session_id": "s1", "tool_input": {"questions": [q]},
                 "tool_response": json.dumps({"answers": {q["header"]: {"selected": selected, "freeText": free,
                                                                        "skipped": skipped}}})}
        self.post(event)

    def answer_form(self, args, text):
        self.post({"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "session_id": "s2", "tool_input": args,
                   "tool_response": {"textResultForLlm": text, "resultType": "success"}})

    def post(self, event):
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))), mock.patch.object(sys, "stdout", io.StringIO()):
            post.main()

    def logged(self, key="picked"):
        try:
            with open(self.log) as f:
                return [json.loads(line)[key] for line in f]
        except OSError:
            return []

    def test_logs_each_vs_code_question_with_session_app_kind_text_and_pick(self):
        with mock.patch.dict(os.environ, {"AMC_HOME": ""}):
            self.answer(question(), ["1. Keep"])
        with open(self.log) as f:
            row = json.loads(f.readline())
        self.assertEqual({k: row[k] for k in ("session", "app", "kind", "picked")},
                         {"session": "s1", "app": "vscode", "kind": "one-way-open", "picked": "recommended"})
        self.assertIn("Which?", row["question"])
        self.answer(question(), ["2. Change"])
        self.answer(question(), ["1. Keep"], free="but only here")
        self.answer(question(), [], skipped=True)
        self.assertEqual(self.logged(), ["recommended", "other", "own words", "declined"])

    def test_logs_each_form_field_on_its_own(self):
        fields = {"a": choice("Ask now: a one-way door nothing settles." + SETTLED, "Layout"),
                  "b": {"type": "boolean", "title": "Keep the log", "default": True,
                        "description": "Ask now: a change to the owner's process." + SETTLED},
                  "c": {"type": "string", "title": "Which repository",
                        "description": "Ask now: a fact or intent only the owner knows." + SETTLED},
                  "off": OFF}
        args = form(TABLE, fields)
        self.assertEqual(ask_user(args), {})
        with mock.patch.dict(os.environ, {"AMC_HOME": "/x"}):
            self.answer_form(args, "User responded: a=1, b=false, c=the wiki")
        self.assertEqual(self.logged(), ["recommended", "other", "own words"])
        self.assertEqual(self.logged("kind"), ["one-way-open", "process-change", "owner-intent"])
        self.assertEqual(set(self.logged("app")), {"amc"})
        self.assertEqual(self.logged("question"), ["Layout", "Keep the log", "Which repository"])

    def test_logs_a_bare_answer_beside_an_empty_anything_off_box_and_a_decline(self):
        args = form(fields={"choice": choice(""), "off": OFF})
        self.answer_form(args, "User responded: 2")
        self.answer_form(args, "User responded: choice=1, choice_words=only here")
        self.answer_form(args, "User declined the request.")
        self.assertEqual(self.logged(), ["other", "own words", "declined"])

    def test_a_streak_of_recommended_answers_no_longer_refuses_the_kind(self):
        for _ in range(6):
            self.answer_form(form(), "User responded: 1")
        self.assertEqual(self.logged(), ["recommended"] * 6)
        self.assertEqual(ask_user(form()), {})


if __name__ == "__main__":
    unittest.main()
