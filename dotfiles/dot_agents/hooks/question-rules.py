#!/usr/bin/env python3
# preToolUse hook: refuses a question to the owner that the attention rules file (attention-rules.json) does not route to
# Ask now. Each question is judged on its own: one per VS Code question, one per field of an AMC form.
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import attention_rules  # noqa: E402
import check_runs  # noqa: E402
import settled  # noqa: E402
from attention_rules import SHOWN, norm  # noqa: E402

ASK = re.compile(r"ask.?questions?|ask_?user", re.I)
OPENING = re.compile(r"^[^\S\n]*Ask now:[^\S\n]*(?P<kind>[^.\n]+?)[^\S\n]*(?:\.|$)", re.I | re.M)
BATCH = re.compile(r"\bbatch \d+ of \d+\b", re.I)
RECOMMENDED = re.compile(r"\brecommended\b", re.I)
TABLE = re.compile(r"^\s*\|.*\|\s*$\n^\s*\|[\s:|-]*-[\s:|-]*\|\s*$", re.M)
OPEN_BOX = re.compile(r"^\W*anything off\W*(?:optional\W*)?$", re.I)
ASK_AGAIN = "Fix it and ask again; never decide it instead because of this refusal"
LOG = os.path.expanduser("~/.local/state/agent-hooks/question-answers.jsonl")


def log_path():
    return os.environ.get("QUESTION_LOG", LOG)


def shows(label):
    return re.compile(r"^[^\S\n]*(?:[-*][^\S\n]+)?" + re.escape(label) + r":[^\S\n]*\S+(?:[^\S\n]+\S+){3,}", re.I | re.M)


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


def open_box(title, options, kind_of_input):
    return not options and kind_of_input in ("string", None) and bool(OPEN_BOX.match(title or ""))


def questions_in(args):
    """Every question in a question tool's arguments, one per question the owner answers, whichever tool sent them.

    VS Code's askQuestions sends a questions list; Copilot's ask_user sends one message with a requestedSchema
    (the form AMC shows, one question per field) or a question with choices (its older form). Each question has a
    name, the text its kind and test are read from, the text its table is read from, and its options."""
    if not isinstance(args, dict):
        return []
    if isinstance(args.get("questions"), list):
        out = []
        for q in args["questions"]:
            text = "\n".join(str(q.get(k) or "") for k in ("message", "question"))
            options = q.get("options") or []
            out.append({"header": q.get("header"), "name": q.get("header") or q.get("question") or "a question",
                        "text": text, "table_text": text, "options": options,
                        "open_box": open_box(q.get("header") or q.get("question"), options, "string"), "required": False})
        return out
    if "requestedSchema" in args or "message" in args:
        schema = args.get("requestedSchema") or {}
        fields = {k: f for k, f in (schema.get("properties") or {}).items() if isinstance(f, dict)}
        required = set(schema.get("required") or [])
        message = args.get("message") or ""
        out = []
        for key, field in fields.items():
            options = field_options(field)
            out.append({"header": key, "name": field.get("title") or key, "field": field,
                        "text": f"{field.get('title') or ''}\n{field.get('description') or ''}", "table_text": message,
                        "options": options, "required": key in required,
                        "open_box": open_box(field.get("title") or key, options, field.get("type"))})
        asked = [q for q in out if not q["open_box"]]
        if len(asked) == 1 and not OPENING.search(asked[0]["text"]):
            asked[0]["text"] = message + "\n" + asked[0]["text"]
        if not asked:
            out.append({"header": "ask_user", "name": "ask_user", "text": message, "table_text": message, "options": [],
                        "open_box": False, "required": False})
        return out
    if "question" in args:
        options = [{"label": str(c), "recommended": bool(RECOMMENDED.search(str(c)))} for c in args.get("choices") or []]
        text = args.get("question") or ""
        return [{"header": "ask_user", "name": "ask_user", "text": text, "table_text": text, "options": options,
                 "open_box": False, "required": False}]
    return []


def kind_of(q, rules):
    """The kind a question names, or None when it names none from the rules file."""
    m = OPENING.search(q["text"])
    return rules["by_name"].get(norm(m.group("kind"))) if m else None


def judge(q, rules):
    name = q["name"]
    if q["open_box"]:
        return [f"{name} is required: the Anything off box is always optional"] if q["required"] else []
    said = q["text"] + "\n" + "\n".join(f"{o.get('label', '')} {o.get('description', '')}" for o in q["options"])
    if any(p.search(said) for p in rules["confirm"]):
        return [f"{name} is a yes/no confirmation (a confirmation of finished work, in {SHOWN}): drop it, and close "
                "with an optional Anything off box instead"]
    m = OPENING.search(q["text"])
    if not m:
        return [f"{name} names no kind. Find its kind in {SHOWN} and ask again with it; decide it yourself only when "
                "that kind's route says so or none applies"]
    kind = rules["by_name"].get(norm(m.group("kind")))
    if kind is None:
        return [f"{name} names a kind that is not in {SHOWN}. Find its kind there and ask again with it; decide it "
                "yourself only when that kind's route says so or none applies"]
    if kind["route"] == "list":
        return [f"{name} is {kind['name']}, which is decided, not asked: decide it, build it, and list it in the final "
                "report as not approved"]
    if kind["route"] != "ask":
        return [f"{name} is {kind['name']}, which is decided, not asked: decide it and record it"]
    found = []
    if kind.get("shows") and not shows(kind["shows"]).search(q["text"]):
        found.append(f"{name} does not show its kind's test: the kind's entry in {SHOWN} says what to show")
    if kind.get("table") and not TABLE.search(q["table_text"]):
        found.append(f"{name} has no table of what is being decided")
    return found + [ASK_AGAIN] if found else found


def problems(questions, rules=None):
    rules = rules or attention_rules.load()
    found = []
    if len(questions) > 1 and "field" not in questions[0] and not any(BATCH.search(q["text"]) for q in questions):
        found.append("several questions with no batch N of M in a message (label each batch)")
    for q in questions:
        found += judge(q, rules)
    return found


def tool_args(event):
    args = event.get("toolArgs", event.get("tool_input", {}))
    return json.loads(args) if isinstance(args, str) else args


def is_question(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    return bool(ASK.search(name))


def app(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    if name.startswith("vscode"):
        return "vscode"
    return "amc" if os.environ.get("AMC_HOME") else "cli"


def settled_problems(event, questions, rules):
    """Searches each asked question against the rulings: a cited ruling that no record held before the turn is
    refused; a question that repeats a ruling is logged, or refused with the ruling named in refuse mode."""
    cfg = settled.config(rules)
    asked = [(q, kind_of(q, rules)) for q in questions if not q["open_box"]]
    asked = [(q, k) for q, k in asked if k and k["route"] == "ask"]
    if not asked:
        return []
    space = settled.workspace(event.get("cwd"))
    index = settled.Index(settled.units(rules, space))
    since = settled.turn_start(event.get("session_id") or event.get("sessionId"))
    found, rows = [], []
    for q, kind in asked:
        found += settled.cited_problems(q["name"], q, index, since)
        hit = settled.match(q, rules, index, since)
        if not hit:
            continue
        mode = cfg.get("mode", "log")
        rows.append(settled.row(event, q, rules, kind["id"], hit, mode, space, app(event)))
        if mode == "refuse" and not settled.cites(q, hit):
            text = " ".join(hit["text"].split())[:200]
            found.append(f"{q['name']} repeats {settled.ref(hit)}: \"{text}\". Decide it from that ruling and record "
                         "it; if the ruling leaves it open, cite the ruling in the question and say what it leaves open")
    settled.write(rows)
    return found


def decide(event):
    if not is_question(event):
        return {}
    rules = attention_rules.load()
    questions = questions_in(tool_args(event))
    found = problems(questions, rules)
    if not found:
        try:
            found = settled_problems(event, questions, rules)
            check_runs.record("settled", "deny" if found else "pass")
        except Exception as error:  # noqa: BLE001 - the ruling search never blocks a question by failing
            check_runs.record("settled", "error", error=str(error)[:200])
    if not found:
        return {}
    reason = ("Question rules: " + " | ".join(found))[:1500]
    return {"permissionDecision": "deny", "permissionDecisionReason": reason,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}
