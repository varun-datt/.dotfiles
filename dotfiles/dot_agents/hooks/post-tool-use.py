#!/usr/bin/env python3
# postToolUse hook: logs, for each question to the owner, its session, app, kind, text and what the owner picked,
# and runs the AFTER checks on what a terminal command left on disk, passing their notes to the agent.
import importlib.util
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_runs  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HERE, f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rules = load("question-rules")
# Checks that judge what a terminal command left on disk, since a shell write never passes the preToolUse write checks.
AFTER = ("knowledge-home",)


def find_answers(value):
    if isinstance(value, dict):
        if isinstance(value.get("answers"), dict):
            return value["answers"]
        for v in value.values():
            found = find_answers(v)
            if found is not None:
                return found
    elif isinstance(value, list):
        for v in value:
            found = find_answers(v)
            if found is not None:
                return found
    elif isinstance(value, str) and '"answers"' in value:
        try:
            return find_answers(json.loads(value[value.index("{"):value.rindex("}") + 1]))
        except ValueError:
            return None
    return None


RESPONDED = re.compile(r"User responded:\s*(?P<answer>.*)", re.S)


def find_text(value, pattern):
    if isinstance(value, str):
        m = pattern.search(value)
        return m.group("answer").strip() if m else None
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    for v in items:
        found = find_text(v, pattern)
        if found is not None:
            return found
    return None


DECLINED = re.compile(r"\bUser (?:declined|cancell?ed|canceled|dismissed|skipped)\b", re.I)


def form_answers(text, keys):
    """ask_user's answer text, "User responded: a=1, b=x, y", split back into its fields; with one question field
    (an empty Anything off box aside) the answer may come bare."""
    names = sorted([*keys, *(k + "_words" for k in keys)], key=len, reverse=True)
    marks = list(re.finditer(r"(?:^|, )(" + "|".join(map(re.escape, names)) + r")=", text)) if names else []
    if not marks:
        return {keys[0]: text} if len(keys) == 1 else None
    return {m.group(1): text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
            for i, m in enumerate(marks)}


def same(given, value):
    given, value = str(given).strip(), str(value).strip()
    return given.lower() == value.lower() or value.startswith(given + ".")


def picked_in_form(q, answers):
    key, field = q["header"], q["field"]
    given = answers.get(key)
    if answers.get(key + "_words"):
        return "own words"
    if given is None or given == "":
        return "declined"
    options = q["options"]
    recommended = [o for o in options if o["recommended"]]
    if recommended and same(given, recommended[0]["value"]):
        return "recommended"
    if field.get("type") == "boolean":
        default = field.get("default")
        return "recommended" if default is not None and same(given, str(default)) else "other"
    parts = [given] if not field.get("items") else [p for p in given.split(", ") if p]
    if options and all(any(same(p, o["value"]) or same(p, o["label"]) for o in options) for p in parts):
        return "other"
    return "own words"


def picked_in_list(q, answer):
    if not isinstance(answer, dict) or answer.get("skipped"):
        return "declined"
    if answer.get("freeText"):
        return "own words"
    recommended = [o.get("label") for o in q["options"] if o.get("recommended")]
    return "recommended" if recommended and answer.get("selected") == recommended else "other"


def app(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    if name.startswith("vscode"):
        return "vscode"
    return "amc" if os.environ.get("AMC_HOME") else "cli"


def rows(event):
    if not rules.is_question(event):
        return []
    args = rules.tool_args(event)
    rest = {k: v for k, v in event.items() if k not in ("toolArgs", "tool_input")}
    asked = [q for q in rules.questions_in(args) if not q["open_box"]]
    if not asked:
        return []
    kinds = rules.attention_rules.load()
    form = "field" in asked[0]
    if form:
        text = find_text(rest, RESPONDED)
        if text is None:
            if not DECLINED.search(json.dumps(rest)):
                return []
            answers = {}
        else:
            answers = form_answers(text, [q["header"] for q in asked])
            if answers is None:
                return []
    else:
        answers = find_answers(rest)
        if answers is None:
            return []
    out = []
    for q in asked:
        kind = rules.kind_of(q, kinds) or {}
        said = (q["field"].get("title") or q["header"]) if form else q["text"]
        out.append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "session": event.get("session_id") or event.get("sessionId"), "app": app(event),
                    "kind": kind.get("id"), "question": " ".join(said.split())[:300],
                    "picked": picked_in_form(q, answers) if form else picked_in_list(q, answers.get(q["header"]))})
    return out


def after_notes(event):
    notes = []
    for name in AFTER:
        try:
            note = load(name).after(event)
        except Exception as error:  # noqa: BLE001 - recorded, then the other checks run
            check_runs.record(name + "-after", "error", error=str(error)[:200])
            continue
        if note:
            check_runs.record(name + "-after", "logged")
            notes.append(note)
    return "\n\n".join(notes)


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        sys.stdout.write("{}")
        return
    try:
        found = rows(event)
        if found:
            path = rules.log_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a") as f:
                for row in found:
                    f.write(json.dumps(row) + "\n")
    except Exception:
        pass
    note = after_notes(event)
    out = {"additionalContext": note, "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}} \
        if note else {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
