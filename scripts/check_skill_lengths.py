#!/usr/bin/env python3
"""Block a commit while any skill's name or description is too long for agents to load it.

The Agent Skills specification caps `name` at 64 characters and `description` at 1,024
(https://agentskills.io/specification). Checks every SKILL.md under the chezmoi root.
"""
import glob, json, os, sys

LIMITS = {"name": 64, "description": 1024}


def front_matter(text):
    """The top-level keys of a SKILL.md front matter, for plain, quoted and block values."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out, key = {}, None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if key and (line.startswith((" ", "\t")) or not line.strip()):
            out[key] = (out[key] + " " + line.strip()).strip()
            continue
        key = None
        name, sep, value = line.partition(":")
        if not sep or name != name.strip():
            continue
        value = value.strip()
        if value[:1] in "|>":
            key, value = name, ""
        elif value[:1] == '"':
            value = json.loads(value)
        elif value[:1] == "'":
            value = value[1:-1].replace("''", "'")
        out[name] = value
    return out


def problems(root):
    found = []
    for path in sorted(glob.glob(os.path.join(root, "**", "SKILL.md*"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            meta = front_matter(f.read())
        for field, limit in LIMITS.items():
            size = len(meta.get(field, ""))
            if size > limit:
                found.append(f"{os.path.relpath(path, root)}: {field} is {size} characters, over {limit}")
    return found


def main():
    root = open(".chezmoiroot").read().strip() if os.path.exists(".chezmoiroot") else "."
    found = problems(root)
    for line in found:
        print(f"check_skill_lengths: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
