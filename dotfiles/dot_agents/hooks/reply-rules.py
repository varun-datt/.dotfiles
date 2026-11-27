#!/usr/bin/env python3
# Stop hook: checks a chat's final reply against the user rules on asking and attention. The asking rules
# block the turn's end once, so the chat sends a corrected reply; the style rules are only recorded.
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import attention_rules  # noqa: E402
import check_runs  # noqa: E402

NAME = "reply-rules"
FIRST = re.compile(r"\b(?:I|I'm|I've|I'll|I'd|me|my|mine|we|we're|we've|we'll|our|ours)\b")
ITEM_ID = re.compile(r"\b(?!(?:UTF|ISO|RFC|BY|SHA|WCAG|CVE|HTTP|ES|GPT|P)-)[A-Z]{2,5}-\d+(?:\.\d+)?\b")
LABELS = re.compile(r"In your \w+|Built, needs an upgrade|In main, nothing to install|On a branch, not merged|Scratch only|Recorded only")
TRY = re.compile(r"\byou try\b|\bwaits? (?:for|on) your try\b|\bwait(?:s|ing)? for you to try\b|\bset (?:it )?(?:to )?To try\b",
                 re.I)
STEPS = re.compile(r"^\s*\d+\.\s", re.M)
ASK = re.compile(r"\byou decide\b|\bsay whether\b|\blet me know\b|\bwould you like\b|\bdo you want\b|"
                 r"\bshould (?:I|this chat|it|we)\b[^.\n]*\?|\bwhich (?:one|option|do you)\b[^.\n]*\?|"
                 r"\btell me (?:which|whether|if)\b|\bconfirm (?:whether|if)\b", re.I)
NEXT = re.compile(r"^\W*Next:?\W", re.M)
OPEN = re.compile(r"still open|everything we discussed is done", re.I)
NOT_APPROVED = re.compile(r"\bnot approved\b", re.I)
NOTHING = re.compile(r"\bnothing\b[^.\n]*\bnot approved\b|\bno\b[^.\n]{0,20}\bnot approved\b", re.I)


CLOSING = re.compile(r"Everything we discussed is done or recorded where it belongs[^.\n]*\.?", re.I)


def prose(text):
    text = CLOSING.sub(" ", text)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"\[[^\]]*\.(?:py|ts|tsx|md|json|zsh|sh)[^\]]*\]", " ", text)
    return re.sub(r"\"[^\"\n]*\"|“[^”\n]*”|^>.*$", " ", text, flags=re.M)


def ask_in_text(reply, plain):
    hits = list(dict.fromkeys(m.group(0) for m in ASK.finditer(plain)))
    if hits:
        return [f"asks you in the reply text ({'; '.join(hits[:3])}): a decision goes through the question tool, "
                "after the Deciding whether to ask sort (Ask now only; else decide it and list it as not approved)"]
    return []


def try_without_steps(reply, plain):
    if TRY.search(plain) and not STEPS.search(reply):
        return ["names a try for the owner without its steps: put the numbered steps to follow in this reply"]
    return []


def task_end_close(reply, plain):
    if not LABELS.search(reply):
        return []
    missing = [] if NEXT.search(reply) else ["a **Next:** line naming the one next action and who takes it"]
    if not OPEN.search(reply):
        missing.append("the list of what is still open (or the closing sentence when nothing is)")
    return [f"ends a task without {' and '.join(missing)}"] if missing else []


LIST_LINE = re.compile(r"\s*(?:[-*]|\d+\.)\s")


def shown_items(reply):
    """Each not-approved item: a line marked not approved, or a list line under a heading marked so."""
    items, lines = [], reply.splitlines()
    for i, line in enumerate(lines):
        if not NOT_APPROVED.search(line) or NOTHING.search(line):
            continue
        rest = re.sub(r"[\W_]+", " ", NOT_APPROVED.sub("", line)).strip()
        if rest and not line.rstrip(" *_`").endswith(":"):
            items.append(line)
            continue
        for below in lines[i + 1:]:
            if LIST_LINE.match(below):
                items.append(below)
            elif below.strip() or items:
                break
    return items


def unworthy_shown(reply, plain):
    worth = attention_rules.review_reasons(attention_rules.load())
    lines = [line.strip()[:80] for line in shown_items(reply) if not any(w in line.lower() for w in worth)]
    if lines:
        return [f"shows {len(lines)} not-approved item(s) without why it is worth your attention ({lines[0]}…): name "
                f"its kind's review reason from {attention_rules.SHOWN}. An item whose kind is not listed for review is "
                "decided and recorded: keep it in the commit or item, not the reply"]
    return []


def confirmation_asked(reply, plain):
    patterns = attention_rules.load()["confirm"]
    hits = [line.strip()[:80] for line in plain.splitlines() if "?" in line and any(p.search(line) for p in patterns)]
    if hits:
        return [f"asks a yes/no confirmation ({hits[0]}): drop it, and close with an optional Anything off box instead"]
    return []


def first_person(reply, plain):
    hits = [m.group(0) for m in FIRST.finditer(plain)]
    return [f"uses first person ({', '.join(dict.fromkeys(hits))})"] if hits else []


def bare_ids(reply, plain):
    hits = []
    for m in ITEM_ID.finditer(plain):
        before = plain[max(0, m.start() - 40):m.start()]
        if before.rfind("(") <= before.rfind(")"):
            hits.append(m.group(0))
    return [f"names items by number alone ({', '.join(dict.fromkeys(hits))}): write name (id)"] if hits else []


BLOCKING = (ask_in_text, confirmation_asked, try_without_steps, task_end_close, unworthy_shown)
LOGGED = (first_person, bare_ids)


def findings(reply):
    plain = prose(reply)
    run = lambda checks: {c.__name__: c(reply, plain) for c in checks if c(reply, plain)}
    return run(BLOCKING), run(LOGGED)


def last_reply(path):
    """The chat's last top-level reply since the owner's last message; workers' messages are skipped."""
    reply, mid = None, None
    with open(path) as f:
        for line in f:
            if '"user.message"' not in line[:60] and '"assistant.message"' not in line[:60]:
                continue
            event = json.loads(line)
            data = event.get("data") or {}
            if data.get("parentToolCallId"):
                continue
            if event.get("type") == "user.message":
                reply, mid = None, None
            elif event.get("type") == "assistant.message" and (data.get("content") or "").strip():
                reply, mid = data["content"], data.get("messageId")
    return reply, mid


def decide(event, log=check_runs):
    if event.get("agent_id") or event.get("agentId"):
        return None
    session = event.get("session_id") or event.get("sessionId") or ""
    path = event.get("transcript_path") or event.get("transcriptPath")
    try:
        reply, mid = last_reply(path)
    except (OSError, TypeError, ValueError) as error:
        log.record(NAME, "unread", session=session, error=str(error)[:200])
        return {"systemMessage": f"Reply rules: not checked ({error})"}
    if not reply or reply.lstrip()[:1] in ("{", "["):
        log.record(NAME, "pass", session=session, message=mid)
        return None
    blocking, logged = findings(reply)
    found = {**blocking, **logged}
    mine = [r for r in log.rows() if r.get("check") == NAME and r.get("session") == session]
    retry = bool(mine) and mine[-1].get("outcome") == "block"
    if not blocking:
        log.record(NAME, "logged" if logged else "pass", session=session, message=mid, rules=sorted(found))
        return None
    if retry:
        log.record(NAME, "unfixed", session=session, message=mid, rules=sorted(found))
        return {"systemMessage": "Reply rules: still broken after one retry: " + "; ".join(sum(blocking.values(), []))}
    log.record(NAME, "block", session=session, message=mid, rules=sorted(found))
    reason = ("Reply rules: your last reply " + "; and ".join(sum(blocking.values(), [])) +
              ". Send the reply again, corrected, as a whole reply the owner can read on its own.")
    return {"decision": "block", "reason": reason,
            "hookSpecificOutput": {"hookEventName": "Stop", "decision": "block", "reason": reason}}


def main():
    try:
        out = decide(json.load(sys.stdin))
    except Exception as error:  # noqa: BLE001 - a broken check must say so, never trap the chat
        check_runs.record(NAME, "error", error=str(error)[:200])
        out = {"systemMessage": f"Reply rules: not checked ({error})"}
    sys.stdout.write(json.dumps(out) if out else "")


if __name__ == "__main__":
    main()
