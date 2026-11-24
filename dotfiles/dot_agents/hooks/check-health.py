#!/usr/bin/env python3
"""Flags a check that went quiet: compares how often each check's trigger happened in the chat logs with how
often the check recorded a run (check_runs.py), and counts its errors, unread inputs and unfixed replies.
--sample N lists recent replies and questions for the weekly judge, by session and message id only."""
import argparse
import collections
import glob
import json
import os
import random
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_runs  # noqa: E402

SESSIONS = os.path.expanduser("~/.copilot/session-state")
QUESTION_TOOLS = ("ask_user", "vscode_askQuestions", "AskUserQuestion")
TRIGGERS = {"plain-questions": "question", "question-rules": "question", "reply-rules": "stop"}


def stamp(text):
    """Seconds since the epoch for a run record's local time or an event's UTC time ending in Z."""
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return when.timestamp()


def iso(seconds):
    return datetime.fromtimestamp(seconds).strftime("%Y-%m-%dT%H:%M:%S")


def event_time(event):
    try:
        return stamp(event["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None


def triggers(root, since):
    """Question-tool calls and chat (not worker) turn ends in session logs since a time."""
    found = collections.Counter()
    shown = []
    for path in glob.glob(os.path.join(root, "*", "events.jsonl")):
        if os.path.getmtime(path) < since:
            continue
        session = os.path.basename(os.path.dirname(path))
        with open(path) as f:
            for line in f:
                if '"tool.execution_start"' not in line[:60] and '"hook.start"' not in line[:60] \
                        and '"assistant.message"' not in line[:60]:
                    continue
                event = json.loads(line)
                at = event_time(event)
                if at is not None and at < since:
                    continue
                data = event.get("data") or {}
                if event["type"] == "tool.execution_start" and data.get("toolName") in QUESTION_TOOLS:
                    found["question"] += 1
                    shown.append((session, data.get("toolCallId"), "question"))
                elif event["type"] == "hook.start" and data.get("hookType") == "agentStop" \
                        and not (data.get("input") or {}).get("agentId"):
                    found["stop"] += 1
                elif event["type"] == "assistant.message" and not data.get("parentToolCallId") \
                        and "not approved" in (data.get("content") or "").lower():
                    shown.append((session, data.get("messageId"), "not-approved list"))
    return found, shown


def report(runs, found, since):
    lines, quiet = [], False
    by_check = collections.defaultdict(collections.Counter)
    for row in runs:
        if stamp(row["time"]) >= since:
            by_check[row["check"]][row["outcome"]] += 1
    for check, trigger in TRIGGERS.items():
        ran = sum(by_check[check].values())
        if found[trigger] and not ran:
            quiet = True
            lines.append(f"QUIET {check}: {found[trigger]} {trigger} events in the chat logs, no recorded run")
        else:
            lines.append(f"ok {check}: {ran} runs for {found[trigger]} {trigger} events")
    for check, outcomes in sorted(by_check.items()):
        bad = {k: v for k, v in outcomes.items() if k in ("error", "unread", "unfixed")}
        if bad:
            lines.append(f"CHECK {check}: " + ", ".join(f"{v} {k}" for k, v in sorted(bad.items())))
    rules = collections.Counter(r for row in runs if row.get("check") == "reply-rules" and stamp(row["time"]) >= since
                                for r in row.get("rules") or [])
    if rules:
        lines.append("reply rules broken (blocked or logged): " + ", ".join(f"{k} {v}" for k, v in rules.most_common()))
    return lines, quiet


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=float, default=7)
    parser.add_argument("--sessions", default=SESSIONS)
    parser.add_argument("--sample", type=int, default=0, help="list N recent questions and not-approved lists to judge")
    args = parser.parse_args(argv)
    runs = check_runs.rows()
    since = time.time() - args.days * 86400
    if runs:
        since = max(since, stamp(runs[0]["time"]))
    found, shown = triggers(args.sessions, since)
    lines, quiet = report(runs, found, since)
    print(f"Check health since {iso(since)} (run records: {check_runs.log_path()})")
    print("\n".join(lines))
    if args.sample:
        print("To judge (session, message or call id, what was shown):")
        for row in random.Random(0).sample(shown, min(args.sample, len(shown))):
            print("  " + " ".join(str(x) for x in row))
    return 1 if quiet else 0


if __name__ == "__main__":
    sys.exit(main())
