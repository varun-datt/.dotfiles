#!/usr/bin/env python3
# preToolUse check: refuses an agent's write of research, notes or gotchas into a code repository that a knowledge base
# covers (they go to the tied knowledge base), and a command that switches off the matching git pre-commit check.
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "knowledge_home", os.path.join(HERE, "..", "skills", "distill", "scripts", "knowledge_home.py"))
home = importlib.util.module_from_spec(spec)
spec.loader.exec_module(home)

WRITE = re.compile(r"create|write|edit|replace|insert|patch", re.I)
TERMINAL = re.compile(r"terminal|bash|shell|run_?command|powershell", re.I)
PATH_KEYS = ("path", "filePath", "file_path", "target_file")
NEW_KEYS = ("new_str", "newString", "new_string", "content", "file_text", "code", "contents")
OLD_KEYS = ("old_str", "oldString", "old_string")
SWITCH_OFF = re.compile(r"hook\.knowledge-home\.enabled", re.I)
PATCH_FILE = re.compile(r"^\*\*\* (Add|Update) File: (.+)$")


def deny(reason):
    return {"permissionDecision": "deny", "permissionDecisionReason": reason,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def first(args, keys):
    for key in keys:
        if isinstance(args.get(key), str):
            return args[key]
    return None


def added(new, old):
    before = set((old or "").splitlines())
    return [line for line in (new or "").splitlines() if line not in before]


def writes(args):
    """(path, added lines) for each file the call writes; a path that does not exist yet is a new file."""
    out = []
    for item in args.get("replacements") or []:
        if isinstance(item, dict) and first(item, PATH_KEYS):
            out.append((first(item, PATH_KEYS), added(first(item, NEW_KEYS), first(item, OLD_KEYS))))
    for edit in args.get("edits") or []:
        if isinstance(edit, dict) and first(args, PATH_KEYS):
            out.append((first(args, PATH_KEYS), added(first(edit, NEW_KEYS), first(edit, OLD_KEYS))))
    patch = args.get("input") if isinstance(args.get("input"), str) else None
    if patch and "*** Begin Patch" in patch:
        current = None
        for line in patch.splitlines():
            m = PATCH_FILE.match(line)
            if m:
                current = [m.group(2).strip(), []]
                out.append(current)
            elif line.startswith("*** "):
                current = None
            elif current is not None and line.startswith("+"):
                current[1].append(line[1:])
    path = first(args, PATH_KEYS)
    if path and not args.get("edits"):
        out.append((path, added(first(args, NEW_KEYS), first(args, OLD_KEYS))))
    return out


def decide(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    args = event.get("toolArgs", event.get("tool_input", {}))
    if isinstance(args, str):
        args = json.loads(args)
    if not isinstance(args, dict):
        return {}
    if TERMINAL.search(name):
        if SWITCH_OFF.search(args.get("command") or ""):
            return deny("Knowledge home: switching off the knowledge-home commit check is the owner's step, not an "
                        "agent's. Put the record in the tied knowledge base, or ask the owner to commit it.")
        return {}
    if not WRITE.search(name):
        return {}
    cwd = event.get("cwd") or os.getcwd()
    for path, lines in writes(args):
        full = path if os.path.isabs(os.path.expanduser(path)) else os.path.join(cwd, path)
        top, found = home.covered(full)
        if not found:
            continue
        rel = os.path.relpath(home.resolved(full), top)
        why = home.judge(top, rel, not os.path.exists(full), lines)
        if why:
            return deny("Knowledge home: " + home.advice(rel, why, found))
    return {}
