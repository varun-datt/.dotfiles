#!/usr/bin/env python3
"""Where a folder's knowledge goes: its tied knowledge base, and the new files that belong there.

  knowledge_home.py tie [FOLDER]   prints the tied knowledge base as JSON ({} when none)
  knowledge_home.py check-staged   git pre-commit: refuses staged knowledge files in a covered code repository

A knowledge base lists the folders it covers in its `.amc/covers.json` ({"folders": ["~/..."]}); the knowledge
bases are the roots in ~/.config/kb/sources.json (or $KB_SOURCES). A folder's tie is the knowledge base whose
listed folder is the longest one holding it, after tracing a git worktree back to its main checkout; a folder two
knowledge bases list ties neither. AMC reads ties the same way (src/host/ties.ts).

In a covered code repository a record stays only if it passes the three-part test: something the repository
runs reads or cites it, a code change could make it false, or anyone working there needs it. The paths below
fail it by their kind, so they are refused: research, notes and scratch folders, a project's plan (a backlog
folder, a root PLAN.md or ROADMAP.md), dated notes outside a decisions folder, new gotchas or learnings files,
and gotchas lines that name no path in the repository. A commit that
must keep one anyway is the owner's to make: git -c hook.knowledge-home.enabled=false commit ...
"""

import json
import os
import re
import subprocess
import sys

SOURCES = "~/.config/kb/sources.json"
FOLDERS = ("research/", "docs/research/", "notes/", "docs/notes/", ".scratch/")
PLANS = ("backlog/",)
PLAN_FILES = {"PLAN.md", "ROADMAP.md"}
TRAPS = re.compile(r"^(gotchas|learnings|lessons|til)\b.*\.md$", re.I)
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}[-_].*\.md$")
DECISIONS = {"decisions", "adr", "adrs", "decision-records"}
TOKEN = re.compile(r"[\w.~/-]*[\w~]")


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def within(root, path):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def bases():
    sources = read_json(os.path.expanduser(os.environ.get("KB_SOURCES", SOURCES))) or {}
    found = []
    for source in sources.get("sources", []):
        root = real(source.get("root", ""))
        covers = read_json(os.path.join(root, ".amc", "covers.json")) or {}
        folders = [real(f) for f in covers.get("folders", []) if isinstance(f, str) and f.strip()]
        if folders:
            found.append({"knowledgeBase": root, "folders": folders})
    return found


def existing(path):
    path = os.path.abspath(os.path.expanduser(path))
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def git(where, *args):
    done = subprocess.run(["git", "-C", where, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else None


def repository(path):
    """The working tree holding path, and where that tree's root really is (a worktree's main checkout)."""
    where = existing(path)
    out = git(where, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir")
    if not out:
        return None, None
    top, common = out.splitlines()[:2]
    top = real(top)
    main = real(os.path.dirname(common)) if os.path.basename(common) == ".git" else top
    return top, main


def resolved(path):
    at = os.path.abspath(os.path.expanduser(path))
    there = existing(at)
    return os.path.normpath(os.path.join(real(there), os.path.relpath(at, there)))


def traced(path):
    at = resolved(path)
    top, main = repository(at)
    if top and main and main != top and within(top, at):
        return os.path.join(main, os.path.relpath(at, top))
    return at


def tie(path, known=None):
    known = bases() if known is None else known
    at = traced(path)
    listers = {}
    for base in known:
        for folder in set(base["folders"]):
            listers[folder] = listers.get(folder, 0) + 1
    best = None
    for base in known:
        for folder in base["folders"]:
            if listers[folder] > 1 or not within(folder, at) or (best and len(folder) <= len(best["folder"])):
                continue
            best = {"knowledgeBase": base["knowledgeBase"], "folder": folder}
    return best


def is_knowledge(top, known):
    if any(top == base["knowledgeBase"] for base in known):
        return True
    try:
        with open(os.path.join(top, "AGENTS.md")) as f:
            return "Layout: knowledge" in f.read()
    except OSError:
        return False


def covered(path, known=None):
    """The tie for a path inside a covered code repository: (repository root, tie), or (None, None)."""
    known = bases() if known is None else known
    top, main = repository(path)
    if not top or is_knowledge(top, known) or is_knowledge(main, known):
        return None, None
    found = tie(top, known)
    return (top, found) if found else (None, None)


def names_a_path(top, line):
    for token in TOKEN.findall(line.replace("`", " ")):
        token = token.split(":")[0].rstrip(".")
        if ("/" in token or "." in token) and not token.startswith(("~", "/")) and os.path.exists(os.path.join(top, token)):
            return True
    return False


def judge(top, rel, new, added=()):
    """Why a file at rel (repository-relative) belongs in the tied knowledge base, or None."""
    rel = rel.replace(os.sep, "/")
    name = rel.rsplit("/", 1)[-1]
    if new:
        for folder in FOLDERS:
            if rel.startswith(folder):
                return f"{folder} holds research and notes"
        if rel.startswith(PLANS) or rel in PLAN_FILES:
            return "a project's plan lives in a project folder in the tied knowledge base's 10-projects"
        if DATED.match(name) and not DECISIONS & set(rel.lower().split("/")[:-1]):
            return "a dated note is research or an event"
    if TRAPS.match(name):
        if new:
            return "a new gotchas or learnings file"
        for line in added:
            text = line.strip()
            if text and not text.startswith(("#", "|---", "| ---")) and not names_a_path(top, text):
                return f"its added line names no file in this repository: {text[:120].rstrip('.')}"
    return None


def advice(rel, why, found):
    return (f"{rel}: {why}. This folder is tied to the knowledge base at {found['knowledgeBase']}; write it there "
            "(its AGENTS.md says where). A record stays in this repository only if something here runs or cites it, "
            "a code change could make it false, or anyone working here needs it.")


def staged(top):
    out = subprocess.run(["git", "-C", top, "diff", "--cached", "--name-status", "--no-renames", "-z", "--diff-filter=AM"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    parts = [p for p in out.split("\0") if p]
    return list(zip(parts[::2], parts[1::2]))


def added_lines(top, rel):
    out = subprocess.run(["git", "-C", top, "diff", "--cached", "-U0", "--no-color", "--", rel],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    return [line[1:] for line in out.splitlines() if line.startswith("+") and not line.startswith("+++")]


def check_staged(where="."):
    top, found = covered(where)
    if not found:
        return []
    problems = []
    for status, rel in staged(top):
        new = status == "A"
        name = rel.rsplit("/", 1)[-1]
        why = judge(top, rel, new, () if new or not TRAPS.match(name) else added_lines(top, rel))
        if why:
            problems.append(advice(rel, why, found))
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["tie"]:
        found = tie(argv[1] if len(argv) > 1 else ".")
        print(json.dumps(found or {}))
        return 0
    if argv[:1] == ["check-staged"]:
        try:
            problems = check_staged()
        except Exception as error:  # noqa: BLE001 - a broken check warns and never blocks a commit
            print(f"knowledge-home: check skipped ({error})", file=sys.stderr)
            return 0
        if problems:
            print("knowledge-home: this commit adds knowledge that belongs in the tied knowledge base:", file=sys.stderr)
            for problem in problems:
                print(f"  {problem}", file=sys.stderr)
            print("Move it there, or, if it passes the test, the owner commits with "
                  "git -c hook.knowledge-home.enabled=false commit ...", file=sys.stderr)
            return 1
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
