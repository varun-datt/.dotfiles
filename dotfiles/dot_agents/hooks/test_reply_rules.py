import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("reply_rules", os.path.join(HERE, "reply-rules.py"))
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)

# Final replies recorded in AMC-294's chat (session 4a4c63dd, 2026-11-22 and 23), shortened.
ASKED_IN_TEXT = ("**Recorded only:** the cost note change (AMC-292).\n\n**Next:** you paste the image.\n\nStill open:\n"
                 "- You decide whether the test-host fix for leaked git settings becomes an item.")
TRY_NO_STEPS = ("**On a branch, not merged:** paths shown one way (AMC-287).\n\n**Next:** you try it.\n\nStill open:\n"
                "- You try AMC-287 (paths shown one way) and press Merge.")
NO_NEXT = "Both done.\n\n**In your instructions:** facts a log shows are stated, not asked."
FIRST_PERSON = ("I've recorded your answers. AMC-291 waits on AMC-289.\n\n**Recorded only:** two items.\n\n"
                "**Next:** you rule.\n\nEverything in this session is done or recorded where it belongs.")
NOTHING_TO_INSTALL = "**In main, nothing to install:** \"Merged into main; no new version (no release note).\" Tests only."


class Transcript:
    def __init__(self, *events):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "events.jsonl")
        with open(self.path, "w") as f:
            for e in events:
                f.write(json.dumps(e) + "\n")


def user(text="go"):
    return {"type": "user.message", "data": {"content": text}}


def said(text, mid="m1", parent=None):
    data = {"messageId": mid, "content": text}
    if parent:
        data["parentToolCallId"] = parent
    return {"type": "assistant.message", "data": data}


class ReplyRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CHECK_RUNS"] = os.path.join(self.tmp.name, "runs.jsonl")

    def tearDown(self):
        os.environ.pop("CHECK_RUNS")

    def stop(self, *events, **extra):
        t = Transcript(*events)
        self.t = t
        return rr.decide({"session_id": "chat-1", "transcript_path": t.path, "stop_hook_active": False, **extra})

    def runs(self):
        return rr.check_runs.rows()

    def test_blocks_the_recorded_asking_breaks_once_each(self):
        for reply, rule in ((ASKED_IN_TEXT, "ask_in_text"), (TRY_NO_STEPS, "try_without_steps"), (NO_NEXT, "task_end_close"),
                            (NOTHING_TO_INSTALL, "task_end_close")):
            os.remove(os.environ["CHECK_RUNS"]) if os.path.exists(os.environ["CHECK_RUNS"]) else None
            out = self.stop(user(), said(reply))
            self.assertEqual(out["decision"], "block", rule)
            self.assertIn(rule, self.runs()[-1]["rules"])

    def test_a_try_with_numbered_steps_and_a_full_close_pass(self):
        reply = ("**On a branch, not merged:** paths shown one way (AMC-287). It waits for your try:\n\n1. Open AMC.\n"
                 "2. Start a chat.\n\n**Next:** you try it.\n\nEverything in this session is done or recorded where it belongs.")
        self.assertIsNone(self.stop(user(), said(reply)))
        self.assertEqual(self.runs()[-1]["outcome"], "pass")

    def test_style_breaks_are_logged_not_blocked(self):
        self.assertIsNone(self.stop(user(), said(FIRST_PERSON)))
        row = self.runs()[-1]
        self.assertEqual((row["outcome"], row["rules"]), ("logged", ["bare_ids", "first_person"]))

    def test_quotes_and_code_are_not_first_person(self):
        blocking, logged = rr.findings('The owner wrote "I want it", and `my-tool` ran.')
        self.assertEqual((blocking, logged), ({}, {}))

    def test_each_not_approved_item_names_why_it_is_worth_attention(self):
        bare = "Done.\n\n**Not approved:**\n- The app keeps its old name.\n- Tests moved to one file."
        self.assertIn("unworthy_shown", rr.findings(bare)[0])
        worth = ("Done.\n\n**Not approved:**\n- The app keeps its old name: changes what you see or do.\n"
                 "- Tests moved to one file: hard to undo.")
        self.assertNotIn("unworthy_shown", rr.findings(worth)[0])
        self.assertIn("unworthy_shown", rr.findings("The milestone is still not approved.")[0])
        self.assertNotIn("unworthy_shown", rr.findings("Nothing here is not approved.")[0])

    def test_low_confidence_alone_does_not_make_an_item_worth_review(self):
        self.assertIn("unworthy_shown", rr.findings("Done.\n\n- Button order, not approved: low confidence.")[0])
        self.assertNotIn("unworthy_shown",
                         rr.findings("Done.\n\n- An assumed default, not approved: fills in what you did not say.")[0])
        self.assertNotIn("unworthy_shown",
                         rr.findings("Done.\n\n- Button order, not approved: low confidence, crosses a trust boundary.")[0])

    def test_blocks_a_yes_no_confirmation_but_not_a_quoted_one(self):
        self.assertIn("confirmation_asked", rr.findings("Done.\n\nDoes this match what you see?")[0])
        self.assertNotIn("confirmation_asked", rr.findings('The owner disliked "does this match?" questions.')[0])
        self.assertNotIn("confirmation_asked", rr.findings("It matches what you see in the app.")[0])

    def test_a_second_stop_after_a_block_records_unfixed_and_lets_the_turn_end(self):
        self.assertEqual(self.stop(user(), said(NO_NEXT))["decision"], "block")
        out = self.stop(user(), said(NO_NEXT), said(NO_NEXT, mid="m2"))
        self.assertNotIn("decision", out)
        self.assertIn("still broken", out["systemMessage"])
        self.assertEqual([r["outcome"] for r in self.runs()], ["block", "unfixed"])

    def test_checks_the_chats_last_reply_and_skips_workers(self):
        out = self.stop(said(NO_NEXT, mid="old"), user(), said("Fine.", mid="m2"), said(NO_NEXT, mid="w", parent="t1"))
        self.assertIsNone(out)
        self.assertEqual(self.runs()[-1]["message"], "m2")
        self.assertIsNone(self.stop(user(), said(NO_NEXT), agent_id="worker-1"))

    def test_an_unreadable_transcript_says_not_checked_and_is_recorded(self):
        out = rr.decide({"session_id": "chat-1", "transcript_path": "/nonexistent/events.jsonl"})
        self.assertIn("not checked", out["systemMessage"])
        self.assertEqual(self.runs()[-1]["outcome"], "unread")
        out = rr.decide({"session_id": "chat-1"})
        self.assertIn("not checked", out["systemMessage"])

    def test_a_reply_that_is_only_data_is_not_read_as_prose(self):
        data = json.dumps({"status": "done", "notes": "the milestone is not approved"})
        self.assertIsNone(self.stop(user(), said(data)))
        self.assertEqual(self.runs()[-1]["outcome"], "pass")

    def test_every_run_leaves_a_record(self):
        self.stop(user(), said("Fine."))
        self.stop(user())
        self.assertEqual([r["outcome"] for r in self.runs()], ["pass", "pass"])


if __name__ == "__main__":
    unittest.main()
