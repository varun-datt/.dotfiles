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

TABLE = "\n\n| Choice | Effect |\n|---|---|\n| a | b |"
WHY = "\nNot predictable: no ruling covers test rules yet."
GOOD = "Ask now: changes the owner's process. Kind: test rules." + WHY + TABLE


def question(message=GOOD, header="q1", options=None):
    return {"header": header, "question": "Which?", "message": message,
            "options": options or [{"label": "1. Keep", "recommended": True}, {"label": "2. Change"}]}


def ask(*questions):
    return hook.decide({"toolName": "vscode_askQuestions", "toolArgs": {"questions": list(questions)}})


def form(message=GOOD, fields=None):
    return {"message": message, "requestedSchema": {"type": "object", "properties": fields or {
        "choice": {"type": "string", "title": "Choice", "enum": ["1. Keep (recommended)", "2. Change"],
                   "default": "1. Keep (recommended)"}}}}


def ask_user(args, claude=False):
    if claude:
        return hook.decide({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": args})
    return hook.decide({"toolName": "ask_user", "toolArgs": args})


def refused(out, text):
    return out.get("permissionDecision") == "deny" and text in out["permissionDecisionReason"]


class QuestionRulesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, "answers.jsonl")
        self.env = mock.patch.dict(os.environ, {"QUESTION_LOG": self.log})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def answer(self, q, selected, free=None):
        event = {"tool_name": "vscode_askQuestions", "tool_input": {"questions": [q]},
                 "tool_response": json.dumps({"answers": {q["header"]: {"selected": selected, "freeText": free,
                                                                        "skipped": False}}})}
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))), mock.patch.object(sys, "stdout", io.StringIO()):
            post.main()

    def test_lets_a_sorted_question_with_a_table_through(self):
        self.assertEqual(ask(question()), {})

    def test_refuses_a_question_without_an_ask_now_reason(self):
        self.assertTrue(refused(ask(question("Which do you want?" + TABLE)), "Ask now"))

    def test_refuses_a_reason_outside_the_five(self):
        self.assertTrue(refused(ask(question("Ask now: it seems useful. Kind: x." + WHY + TABLE)), "Ask now"))
        self.assertTrue(refused(ask(question("Ask now: needs the owner's judgement. Kind: x." + WHY + TABLE)), "Ask now"))
        self.assertEqual(ask(question("Ask now: research says the owner's judgement is needed. Kind: x." + WHY + TABLE)), {})

    def test_refuses_a_question_without_a_reason_its_answer_cannot_be_predicted(self):
        for message in ("Ask now: hard to undo. Kind: x." + TABLE, "Ask now: hard to undo. Kind: x.\nNot predictable: yes." + TABLE):
            self.assertTrue(refused(ask(question(message)), "Not predictable"))
        self.assertEqual(ask(question("Ask now: a fact about the owner's work. Kind: which repo.")), {})

    def test_refuses_approving_finished_work(self):
        options = [{"label": "1. Approve as built", "recommended": True}, {"label": "2. Change something"}]
        self.assertTrue(refused(ask(question(options=options)), "finished work"))

    def test_refuses_a_non_trivial_question_without_a_table(self):
        self.assertTrue(refused(ask(question("Ask now: hard to undo. Kind: branch layout.")), "no table"))

    def test_a_fact_about_the_owners_work_needs_no_table(self):
        self.assertEqual(ask(question("Ask now: a fact about the owner's work. Kind: which repo.")), {})

    def test_refuses_several_questions_without_a_batch_label(self):
        self.assertTrue(refused(ask(question(header="a"), question(header="b")), "batch N of M"))
        self.assertEqual(ask(question(GOOD.replace("rules.", "rules. Batch 1 of 2."), header="a"), question(header="b")), {})

    def test_refuses_a_kind_taken_by_reflex_five_times(self):
        q = question()
        for _ in range(4):
            self.answer(q, ["1. Keep"])
        self.assertEqual(ask(q), {})
        self.answer(q, ["1. Keep"])
        self.assertTrue(refused(ask(q), "last 5 times"))

    def test_an_override_resets_the_streak(self):
        q = question()
        for _ in range(4):
            self.answer(q, ["1. Keep"])
        self.answer(q, ["2. Change"])
        self.answer(q, ["1. Keep"], free="but only here")
        self.assertEqual(ask(q), {})

    def test_logs_kind_and_whether_the_recommendation_was_taken(self):
        self.answer(question(), ["2. Change"])
        with open(self.log) as f:
            row = json.loads(f.readline())
        self.assertEqual((row["kind"], row["reason"], row["took_recommended"]),
                         ("test rules", "changes the owner's process", False))

    def answer_form(self, args, text):
        event = {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": args,
                 "tool_response": {"textResultForLlm": text, "resultType": "success"}}
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))), mock.patch.object(sys, "stdout", io.StringIO()):
            post.main()

    def logged(self):
        try:
            with open(self.log) as f:
                return [json.loads(line)["took_recommended"] for line in f]
        except OSError:
            return []

    def test_ask_user_form_is_checked_in_both_event_shapes(self):
        for claude in (False, True):
            self.assertEqual(ask_user(form(), claude), {})
            self.assertTrue(refused(ask_user(form("Which do you want?" + TABLE), claude), "Ask now"))
            self.assertTrue(refused(ask_user(form("Ask now: hard to undo. Kind: branch layout."), claude), "no table"))

    def test_ask_user_older_form_is_checked(self):
        self.assertTrue(refused(ask_user({"question": "Which?", "choices": ["Keep", "Change"]}), "Ask now"))
        self.assertEqual(ask_user({"question": GOOD, "choices": ["Keep (recommended)", "Change"]}), {})

    def test_ask_user_refuses_approving_finished_work_in_a_field(self):
        fields = {"ok": {"type": "string", "enum": ["Approve as built", "Change it"]}}
        self.assertTrue(refused(ask_user(form(fields=fields)), "finished work"))

    def test_ask_user_one_form_needs_no_batch_label(self):
        fields = {"a": {"type": "string", "enum": ["1", "2"]}, "b": {"type": "boolean", "default": True}}
        self.assertEqual(ask_user(form(fields=fields)), {})

    def test_ask_user_plain_words_are_checked(self):
        out = ask_user(form(GOOD + "\nRun `npm test` first?"))
        self.assertTrue(refused(out, "Plain words"))
        fields = {"how": {"type": "string", "enum": ["1. Use --force", "2. Skip"]}}
        self.assertTrue(refused(ask_user(form(fields=fields)), "--force"))

    def test_logs_an_ask_user_answer_against_its_recommendation(self):
        fields = {"a": {"type": "string", "enum": ["1. Keep", "2. Change"], "default": "1. Keep"},
                  "b": {"type": "array", "items": {"enum": ["x", "y"]}},
                  "c": {"type": "boolean", "default": True}}
        args = form(fields=fields)
        self.answer_form(args, "User responded: a=1. Keep, b=x, y, c=true")
        self.answer_form(args, "User responded: a=1, c=true")
        self.answer_form(args, "User responded: a=2. Change, c=true")
        self.answer_form(args, "User responded: a=1. Keep, a_words=but only here, c=true")
        self.answer_form(form(), "User responded: 2")
        self.answer_form(form(), "User responded: 1. Keep (recommended)")
        self.answer_form(args, "User cancelled the request.")
        self.assertEqual(self.logged(), [True, True, False, False, False, True])

    def test_ask_user_answers_count_toward_the_streak(self):
        for _ in range(5):
            self.answer_form(form(), "User responded: 1. Keep (recommended)")
        self.assertTrue(refused(ask_user(form()), "last 5 times"))


if __name__ == "__main__":
    unittest.main()
