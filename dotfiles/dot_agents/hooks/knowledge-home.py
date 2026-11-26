#!/usr/bin/env python3
# preToolUse check: refuses an agent's write of research, notes or gotchas into a code repository that a knowledge base
# covers (they go to the tied knowledge base). after() is its postToolUse half: it finds such files a terminal command
# left on disk, however it wrote them, and tells the agent once per file version.
import hashlib
import importlib.util
import json
import os
import re
import subprocess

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


MOVES = re.compile(r"(?:^|[;&|(]\s*)(?:cd|pushd)\s+([^\s;&|)]+)|\bgit\s+-C\s+([^\s;&|)]+)")


def folders(command, cwd):
    out = [cwd]
    for m in MOVES.finditer(command or ""):
        target = os.path.expanduser((m.group(1) or m.group(2)).strip("'\""))
        out.append(os.path.normpath(os.path.join(cwd, target)))
    return out


def worth_judging(rel):
    name = rel.rsplit("/", 1)[-1]
    return rel.startswith(home.FOLDERS) or bool(home.DATED.match(name) or home.TRAPS.match(name))


def changed(top):
    """(path, new) for each added or changed file in the working tree, untracked ones included."""
    out = subprocess.run(["git", "-C", top, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=5).stdout
    found = []
    for entry in out.split("\0"):
        if len(entry) > 3 and "D" not in entry[:2]:
            found.append((entry[3:], entry[:2] == "??" or entry[0] == "A"))
    return found


def added_since_head(top, rel):
    out = subprocess.run(["git", "-C", top, "diff", "HEAD", "-U0", "--no-color", "--", rel],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=5).stdout
    return [line[1:] for line in out.splitlines() if line.startswith("+") and not line.startswith("+++")]


def seen_path(top):
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(cache, "agent-hooks", "knowledge-after", hashlib.sha1(top.encode()).hexdigest() + ".json")


def after(event):
    """postToolUse: a note for the agent naming files a terminal command left that belong in the tied knowledge base."""
    if not TERMINAL.search(event.get("toolName") or event.get("tool_name") or ""):
        return None
    args = event.get("toolArgs", event.get("tool_input", {}))
    if isinstance(args, str):
        args = json.loads(args)
    command = (args.get("command") or "") if isinstance(args, dict) else ""
    cwd = event.get("cwd") or os.getcwd()
    notes, tops = [], set()
    for folder in folders(command, cwd):
        top, found = home.covered(folder)
        if not found or top in tops:
            continue
        tops.add(top)
        flagged = {}
        for rel, new in changed(top):
            if not worth_judging(rel):
                continue
            full = os.path.join(top, rel)
            lines = () if new or not home.TRAPS.match(rel.rsplit("/", 1)[-1]) else added_since_head(top, rel)
            why = home.judge(top, rel, new, lines)
            if why:
                st = os.stat(full)
                flagged[rel] = [st.st_mtime_ns, st.st_size, home.advice(rel, why, found)]
        path = seen_path(top)
        seen = home.read_json(path) or {}
        notes += [v[2] for rel, v in flagged.items() if seen.get(rel) != v[:2]]
        if flagged != {} or seen:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                json.dump({rel: v[:2] for rel, v in flagged.items()}, f)
    if not notes:
        return None
    return ("Knowledge home: this command left files that belong in the tied knowledge base. Move each one there now; "
            "the commit check refuses them.\n- " + "\n- ".join(notes))
