#!/usr/bin/env python3
# postToolUse hook: logs, for each answered question to the owner, its kind and whether the owner took the recommendation,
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


def form_answers(text, fields):
    """ask_user's answer text, "User responded: a=1, b=x, y", split back into its fields; one field may come bare."""
    keys = sorted([*fields, *(f + "_words" for f in fields)], key=len, reverse=True)
    marks = list(re.finditer(r"(?:^|, )(" + "|".join(map(re.escape, keys)) + r")=", text)) if keys else []
    if not marks:
        return {next(iter(fields)): text} if len(fields) == 1 else None
    return {m.group(1): text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
            for i, m in enumerate(marks)}


def took_form_recommendation(q, answers):
    picked_any = False
    for name, field in q["fields"].items():
        recommended = [o for o in rules.field_options(field) if o["recommended"]]
        given = answers.get(name)
        if answers.get(name + "_words"):
            return False
        if not recommended:
            if given and field.get("type") == "string" and not field.get("enum") and not field.get("oneOf"):
                return False
            continue
        value = recommended[0]["value"]
        if given is None or not (given == value or value.startswith(given + ".") or given.lower() == value.lower()):
            return False
        picked_any = True
    return picked_any


def rows(event):
    if not rules.is_question(event):
        return []
    args = rules.tool_args(event)
    rest = {k: v for k, v in event.items() if k not in ("toolArgs", "tool_input")}
    out = []
    for q in rules.questions_in(args):
        sorted_as = rules.opening(q)
        if sorted_as is None:
            continue
        if "fields" in q:
            text = find_text(rest, RESPONDED)
            answers = form_answers(text, q["fields"]) if text is not None else None
            if answers is None:
                continue
            took = took_form_recommendation(q, answers)
        else:
            answers = find_answers(rest)
            answer = (answers or {}).get(q.get("header"))
            if not isinstance(answer, dict) or answer.get("skipped"):
                continue
            recommended = [o.get("label") for o in q.get("options") or [] if o.get("recommended")]
            took = bool(recommended) and answer.get("selected") == recommended and not answer.get("freeText")
        out.append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "reason": sorted_as[0], "kind": sorted_as[1],
                    "header": q.get("header"), "took_recommended": took})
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
