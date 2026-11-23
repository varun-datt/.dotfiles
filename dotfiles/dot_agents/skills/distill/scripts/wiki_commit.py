#!/usr/bin/env python3
"""Commit the notes a session added or changed in the wiki, by the wiki's own commit rule.

  wiki_commit.py PATH... -m MESSAGE [--root DIR]

Commits only PATH (git commit --only), locally, with the pre-commit hook on, after the
wiki's scripts/vault_validator.py shows no error in those paths. Refuses a path outside
the wiki or one that no longer exists (deleting a note needs the owner's approval).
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
        if len(fields) == 3 and any(fields[2].startswith((rel + ":", rel + " ")) for rel in rels):
            errors.append(line)
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("-m", "--message", required=True)
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    args = ap.parse_args(argv)

    root = Path(os.path.realpath(os.path.expanduser(args.root)))
    rels = []
    for p in args.paths:
        full = Path(os.path.realpath(os.path.expanduser(p) if os.path.isabs(os.path.expanduser(p)) else root / p))
        if not full.is_relative_to(root):
            print(f"wiki_commit: {p} is outside {root}", file=sys.stderr)
            return 2
        if not full.is_file():
            print(f"wiki_commit: {p} does not exist; deleting a note needs the owner's approval", file=sys.stderr)
            return 2
        rels.append(full.relative_to(root).as_posix())

    def git(*a):
        return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, stdin=subprocess.DEVNULL)

    if not git("status", "--porcelain", "--", *rels).stdout.strip():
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
    done = git("commit", "--only", "-m", args.message, "--", *rels)
    print(done.stdout, end="")
    print(done.stderr, end="", file=sys.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
