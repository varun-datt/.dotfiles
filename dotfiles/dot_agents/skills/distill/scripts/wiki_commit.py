#!/usr/bin/env python3
"""Commit the notes a session added or changed in the wiki, by the wiki's own commit rule.

  wiki_commit.py PATH... -m MESSAGE [-m BODY]... [--root DIR]

Commits only PATH (git commit --only), locally, with the pre-commit hook on, after the
wiki's scripts/vault_validator.py shows no error in those paths. A PATH may be a folder.
Refuses a path outside the wiki or one that no longer exists (deleting a note needs the
owner's approval), unless every file it held is staged as renamed (git mv) into another PATH.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_ROOT = Path.home() / "sandbox" / "wiki"


def validator_errors(root, rels):
    script = root / "scripts" / "vault_validator.py"
    if not script.is_file():
        return []
    out = subprocess.run(
        [sys.executable, "-B", str(script), "--root", str(root)],
        cwd=root, capture_output=True, text=True, stdin=subprocess.DEVNULL,
    ).stdout
    errors = []
    for line in out.splitlines():
        if not line.startswith("ERROR"):
            continue
        fields = line.split(None, 2)
        if len(fields) == 3 and any(fields[2].startswith((rel + ":", rel + " ", rel + "/")) for rel in rels):
            errors.append(line)
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("-m", "--message", required=True, action="append")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    args = ap.parse_args(argv)

    root = Path(os.path.realpath(os.path.expanduser(args.root)))
    rels = []
    gone = []
    for p in args.paths:
        full = Path(os.path.realpath(os.path.expanduser(p) if os.path.isabs(os.path.expanduser(p)) else root / p))
        if not full.is_relative_to(root):
            print(f"wiki_commit: {p} is outside {root}", file=sys.stderr)
            return 2
        rel = full.relative_to(root).as_posix()
        if full.is_file() or full.is_dir():
            rels.append(rel)
        else:
            gone.append((p, rel))

    def git(*a):
        return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def under(path, folders):
        return any(path == f or path.startswith(f + "/") for f in folders)

    if gone:
        renamed = {}
        fields = git("diff", "--cached", "-M", "--name-status", "-z", "HEAD").stdout.split("\0")
        i = 0
        while i < len(fields) - 1:
            if fields[i].startswith("R"):
                renamed[fields[i + 1]] = fields[i + 2]
                i += 3
            else:
                i += 2
        for p, rel in gone:
            held = git("ls-tree", "-r", "--name-only", "-z", "HEAD", "--", rel).stdout.split("\0")
            held = [f for f in held if f]
            if not held or any(f not in renamed or not under(renamed[f], rels) for f in held):
                print(f"wiki_commit: {p} does not exist; deleting a note needs the owner's approval", file=sys.stderr)
                return 2

    if not git("status", "--porcelain", "--", *rels, *(rel for _, rel in gone)).stdout.strip():
        print("wiki_commit: nothing to commit")
        return 0

    errors = validator_errors(root, rels)
    if errors:
        print("wiki_commit: the validator found errors; nothing committed", file=sys.stderr)
        print("\n".join(errors), file=sys.stderr)
        return 1

    added = git("add", "--", *rels)
    if added.returncode:
        print(added.stderr, end="", file=sys.stderr)
        return added.returncode
    messages = [arg for m in args.message for arg in ("-m", m)]
    done = git("commit", "--only", *messages, "--", *rels, *(rel for _, rel in gone))
    print(done.stdout, end="")
    print(done.stderr, end="", file=sys.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
