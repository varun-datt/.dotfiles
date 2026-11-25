#!/usr/bin/env python3
# preToolUse hook: refuses a question to the owner that breaks the user rules "Deciding whether to ask" and "Asking me to decide".
import json
import os
import re

ASK = re.compile(r"ask.?questions?|ask_?user", re.I)
REASONS = ("hard to undo", "changes a lot for the owner", "changes the owner's process",
           "research says the owner's judgement is needed", "a fact about the owner's work")
OPENING = re.compile(r"^\s*Ask now:\s*(?P<reason>[^.\n]+?)\s*\.\s*Kind:\s*(?P<kind>[^.\n]+)", re.I)
UNPREDICTABLE = re.compile(r"\bNot predictable:[^\S\n]*\S+(?:[^\S\n]+\S+){3,}", re.I)
BUILT = re.compile(r"\b(?:approve|accept|keep)\b[^.\n]{0,30}\bas (?:built|is)\b|\balready built\b", re.I)
BATCH = re.compile(r"\bbatch \d+ of \d+\b", re.I)
RECOMMENDED = re.compile(r"\brecommended\b", re.I)
TABLE = re.compile(r"^\s*\|.*\|\s*$\n^\s*\|[\s:|-]*-[\s:|-]*\|\s*$", re.M)
STREAK = 5
LOG = os.path.expanduser("~/.local/state/agent-hooks/question-answers.jsonl")


def log_path():
    return os.environ.get("QUESTION_LOG", LOG)


def norm(text):
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))


def opening(question):
    m = OPENING.search(question.get("message") or question.get("question") or "")
    if not m or norm(m.group("reason")) not in REASONS:
        return None
    return norm(m.group("reason")), norm(m.group("kind"))


def answered(kind):
    try:
        with open(log_path()) as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []
    return [r.get("took_recommended") for r in rows if r.get("kind") == kind]


def problems(questions):
    found = []
    if len(questions) > 1 and not any(BATCH.search(q.get("message") or "") for q in questions):
        found.append("several questions with no batch N of M in a message (label each batch)")
    for q in questions:
        name = q.get("header") or q.get("question") or "a question"
        sorted_as = opening(q)
        if sorted_as is None:
            found.append(f"{name} does not open its message with Ask now: <reason>. Kind: <kind>. where the reason is one of: "
                         + "; ".join(REASONS) + ". A choice with none of these reasons is Review later: decide it, build it, "
                         "and list it in the final report as not approved, grouped by feature")
            continue
        reason, kind = sorted_as
        if reason != "a fact about the owner's work" and not UNPREDICTABLE.search(q.get("message") or ""):
            found.append(f"{name} has no 'Not predictable: <why>' line saying why the owner's answer cannot be predicted "
                         "from the rulings, the instructions and the owner's past answers. Ask now needs both that and the "
                         "reason; a choice whose answer can be predicted is Review later: decide it, build it, and list it "
                         "in the final report as not approved")
        if reason != "a fact about the owner's work" and not TABLE.search(q.get("message") or ""):
            found.append(f"{name} has no table of what is being decided in its message")
        for option in q.get("options") or []:
            if BUILT.search(f"{option.get('label', '')} {option.get('description', '')}"):
                found.append(f"{name} asks to approve finished work ({option.get('label', '')}): that is Review later, "
                             "listed in the final report, not asked")
                break
        recent = answered(kind)[-STREAK:]
        if len(recent) == STREAK and all(recent):
            found.append(f"{name}: the owner took the recommendation the last {STREAK} times a question of kind {kind} was "
                         "asked. Stop asking it: record its answer as a skill default or a ruling, decide it, and list it "
                         "in the final report as not approved")
    return found


def field_options(field):
    """The options a requestedSchema field offers, each with its label and whether it is the recommended one."""
    default = field.get("default")
    if isinstance(default, list):
        default = None
    items = field.get("items") or {}
    choices = [(str(v), str(v)) for v in field.get("enum") or items.get("enum") or []]
    choices += [(str(o.get("const")), str(o.get("title") or o.get("const"))) for o in field.get("oneOf") or items.get("anyOf") or []]
    return [{"label": label, "value": value,
             "recommended": (default is not None and value == str(default)) or bool(RECOMMENDED.search(label))}
            for value, label in choices]


def questions_in(args):
    """Every question in a question tool's arguments, in one shape, whichever tool sent them.

    VS Code's askQuestions sends a questions list; Copilot's ask_user sends one message with a requestedSchema
    (the elicitation form AMC uses) or a question with choices (its older form)."""
    if not isinstance(args, dict):
        return []
    if isinstance(args.get("questions"), list):
        return args["questions"]
    if "requestedSchema" in args or "message" in args:
        fields = (args.get("requestedSchema") or {}).get("properties") or {}
        options = [o for f in fields.values() if isinstance(f, dict) for o in field_options(f)]
        return [{"header": "ask_user", "message": args.get("message") or "", "options": options, "fields": fields}]
    if "question" in args:
        options = [{"label": str(c), "recommended": bool(RECOMMENDED.search(str(c)))} for c in args.get("choices") or []]
        return [{"header": "ask_user", "message": args.get("question") or "", "options": options}]
    return []


def tool_args(event):
    args = event.get("toolArgs", event.get("tool_input", {}))
    return json.loads(args) if isinstance(args, str) else args


def is_question(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    return bool(ASK.search(name))


def decide(event):
    if not is_question(event):
        return {}
    found = problems(questions_in(tool_args(event)))
    if not found:
        return {}
    reason = "Question rules: " + " | ".join(found)
    reason = reason[:1500]
    return {"permissionDecision": "deny", "permissionDecisionReason": reason,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}
