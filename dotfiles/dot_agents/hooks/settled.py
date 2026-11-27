#!/usr/bin/env python3
"""Searches a question to the owner against the recorded rulings and the owner's past answers, and checks the
rulings it cites. Read by question-rules.py; its settings are the rules file's settled_check section.

A ruling is one dated row of a plan's decision table, one paragraph of an item file or the state file, or one row of
the answer log. A question is scored against each by BM25, divided by the most its words could score, so a long
question is not favoured; the best ruling at or over the threshold is the match. A ruling line written since the
turn began (by git blame, else the file's time) is never a match and never resolves a citation.

    settled.py review [--since YYYY-MM-DD]       the matches logged since a day, numbered, with the share marked wrong
    settled.py mark --wrong 2,5 [--since ...]     record the owner's verdicts on that numbered list
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime

STOP = frozenset("a an the of for to in on and or is are was be been do does did how what which why when where who can "
                 "should would could we our it its this that these those with by from at as not i you your very into "
                 "than then there here any all one each now just only also so if".split())
WORD = re.compile(r"[a-z0-9]+")
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
LABEL = re.compile(r"\b\d{1,2}[a-z]{1,3}\b(?<!\dst)(?<!\dnd)(?<!\drd)(?<!\dth)")
ITEM = re.compile(r"\b[A-Z]{2,5}-\d+\b")
PAREN = re.compile(r"\(([^()]*)\)")
CITER = re.compile(r"\b(?:owner|plan|ruling|rulings|ruled|human)\b", re.I)
BARE = re.compile(r"\brulings?\s+(\d{1,2}[a-z]{1,3})\b", re.I)
ROW = re.compile(r"^\|\s*(20\d\d-\d\d-\d\d)\s*\|")
SETTLED_LOG = os.path.expanduser("~/.local/state/agent-hooks/settled-matches.jsonl")
SESSIONS = os.path.expanduser("~/.copilot/session-state")
K1, B = 1.2, 0.75


def log_path():
    return os.environ.get("SETTLED_LOG", SETTLED_LOG)


def stem(w):
    """A word without its plural or verb ending, so "opens" and "opened" meet "open"."""
    for end in ("ing", "ed", "es", "s"):
        if len(w) > len(end) + 3 and w.endswith(end) and not w.endswith("ss"):
            return w[:-len(end)]
    return w


def tokens(text):
    return [stem(w) for w in WORD.findall((text or "").lower()) if w not in STOP and len(w) > 1]


def config(rules):
    return rules.get("settled_check") or {}


def workspace(cwd):
    """The name of the repository holding a folder, by its main checkout, so a worktree names its repository."""
    if not cwd:
        return None
    out = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if out.returncode:
        return os.path.basename(os.path.normpath(cwd))
    return os.path.basename(os.path.dirname(out.stdout.strip().rstrip("/")))


def record_files(cfg, space):
    paths = [os.path.expanduser(p) for p in (cfg.get("records") or {}).get(space or "", [])]
    if cfg.get("state") and space:
        paths.append(os.path.expanduser(cfg["state"].replace("{workspace}", space)))
    files = []
    for p in paths:
        files += sorted(glob.glob(p)) if any(c in p for c in "*?[") else [p]
    return [f for f in files if os.path.isfile(f)]


def units_in_file(path):
    """A file's rulings: its dated table rows when it has any, else its paragraphs and list items, leaving out front
    matter, headings, HTML comments, code and checklist lines."""
    try:
        with open(path) as f:
            lines = f.read().split("\n")
    except OSError:
        return []
    rows = [{"path": path, "line": i, "text": t, "date": ROW.match(t).group(1)}
            for i, t in enumerate(lines, 1) if ROW.match(t)]
    if rows:
        return rows
    out, start, buf, fence = [], 0, [], False
    front = bool(lines) and lines[0].strip() == "---"

    def flush():
        if buf:
            out.append({"path": path, "line": start, "text": " ".join(buf), "date": None})
            buf.clear()

    for i, t in enumerate(lines, 1):
        s = t.strip()
        if front:
            if i > 1 and s == "---":
                front = False
            continue
        if s.startswith("```"):
            fence = not fence
            flush()
            continue
        if fence or not s or s.startswith(("#", "<!--", "- [ ]", "- [x]", "|")):
            flush()
            continue
        if s.startswith(("- ", "* ")) or re.match(r"\d+\. ", s):
            flush()
        if not buf:
            start = i
        buf.append(s)
    flush()
    return out


def answer_units(rules, space):
    path = rules.get("_answers") or os.environ.get("QUESTION_LOG") or os.path.expanduser(
        "~/.local/state/agent-hooks/question-answers.jsonl")
    out = []
    try:
        with open(path) as f:
            for n, line in enumerate(f, 1):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not row.get("question") or row.get("workspace") not in (None, space):
                    continue
                out.append({"path": path, "line": n, "answer": True, "date": (row.get("time") or "")[:10],
                            "text": f"{row['question']} (answered {row.get('time', '')[:16]}, picked "
                                    f"{row.get('picked')})"})
    except OSError:
        pass
    return out


def units(rules, space):
    cfg = config(rules)
    found = []
    for path in record_files(cfg, space):
        found += units_in_file(path)
    return found + answer_units(rules, space)


class Index:
    def __init__(self, found):
        self.units = found
        self.docs = [collections.Counter(tokens(u["text"])) for u in found]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1
        self.df = collections.Counter(w for d in self.docs for w in d)

    def idf(self, w):
        n = len(self.docs)
        return math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))

    def ranked(self, text):
        """Each ruling's score, as a share of the most the question's words could score, best first."""
        words = tokens(text)
        most = sum(self.idf(w) for w in words)
        if not most:
            return []
        out = []
        for i, d in enumerate(self.docs):
            s = sum(self.idf(w) * d[w] * (K1 + 1) / (d[w] + K1 * (1 - B + B * self.lens[i] / self.avg))
                    for w in words if w in d)
            if s:
                out.append((s / most, self.units[i]))
        out.sort(key=lambda p: -p[0])
        return out


def stamp(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def turn_start(session, root=None):
    """When the owner's last message in a session arrived, from its Copilot session log, or None."""
    if not session:
        return None
    path = os.path.join(root or os.environ.get("COPILOT_SESSIONS", SESSIONS), session, "events.jsonl")
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size, back = f.tell(), 1 << 20
            while True:
                f.seek(max(0, size - back))
                chunk = f.read().decode("utf-8", "replace")
                for line in reversed(chunk.split("\n")):
                    if '"type":"user.message"' in line.replace(" ", ""):
                        try:
                            return stamp(json.loads(line)["timestamp"])
                        except (ValueError, KeyError):
                            continue
                if back >= size:
                    return None
                back *= 4
    except OSError:
        return None


def written_at(unit):
    """When a ruling's line was last written: its commit time by git blame, now when it is not committed, else the
    file's time when the file is outside git. An answer log row is written by the hook, so it counts as its own time."""
    if unit.get("answer"):
        return 0
    path, folder = unit["path"], os.path.dirname(unit["path"])
    out = subprocess.run(["git", "-C", folder, "blame", "--porcelain", "-L", f"{unit['line']},{unit['line']}", "--",
                          os.path.basename(path)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if out.returncode == 0:
        if out.stdout.startswith("0" * 40):
            return time.time()
        m = re.search(r"^committer-time (\d+)", out.stdout, re.M)
        if m:
            return int(m.group(1))
    try:
        return os.path.getmtime(path)
    except OSError:
        return time.time()


def before_turn(unit, since):
    return since is None or written_at(unit) < since


def query(q, rules):
    """The words a question asks with: its text without the kind's opening, the kind's test line and labels."""
    shown = {k.get("shows", "").lower() for k in rules["kinds"] if k.get("shows")}
    keep = []
    for line in q["text"].split("\n"):
        s = line.strip()
        if re.match(r"(?:[-*]\s+)?Ask now:", s, re.I) or any(s.lower().lstrip("-* ").startswith(x + ":") for x in shown):
            continue
        keep.append(s)
    return re.sub(r"\bbatch \d+ of \d+\b|\b\d{1,2}[a-z]{1,3}\s*:", " ", " ".join(keep), flags=re.I)


def match(q, rules, index, since):
    """The ruling a question repeats, with its score, or None."""
    threshold = config(rules).get("threshold", 0.7)
    for score, unit in index.ranked(query(q, rules))[:5]:
        if score < threshold:
            return None
        if before_turn(unit, since):
            return {"score": round(score, 2), **unit}
    return None


def citations(text):
    """The rulings a question cites: a parenthesis naming the owner, the plan or a ruling with a date or a label, and
    a bare "ruling 4e". Each is its text, its date and the labels and item ids it names."""
    out = []
    for m in PAREN.finditer(text):
        body = m.group(1)
        dates, labels = DATE.findall(body), LABEL.findall(DATE.sub(" ", body)) + ITEM.findall(body)
        if CITER.search(body) and (dates or labels):
            out.append({"text": m.group(0), "date": dates[0] if dates else None, "labels": labels})
    outside = PAREN.sub(" ", text)
    for m in BARE.finditer(outside):
        out.append({"text": m.group(0), "date": None, "labels": [m.group(1)]})
    return out


def resolves(cite, unit):
    text = unit["text"]
    if cite["date"] and cite["date"] != unit.get("date") and cite["date"] not in text:
        return False
    return all(re.search(r"\b" + re.escape(lab) + r"\b", text, re.I) for lab in cite["labels"])


def ref(unit):
    home = os.path.expanduser("~")
    path = unit["path"].replace(home, "~", 1)
    return f"{path}:{unit['line']}"


def cited_problems(name, q, index, since):
    found = []
    for cite in citations(q["text"]):
        hits = [u for u in index.units if resolves(cite, u)]
        if not hits:
            found.append(f"{name} cites {cite['text']}, which no recorded ruling holds: cite a ruling as its record "
                         "reads it, or decide without it")
        elif not any(before_turn(u, since) for u in hits[:20]):
            found.append(f"{name} cites {cite['text']}, which only {ref(hits[0])} holds, written since the owner's "
                         "last message: a ruling is recorded from the owner's words before a question cites it")
    return found


def cites(q, unit):
    return any(resolves(c, unit) for c in citations(q["text"]))


def row(event, q, rules, kind, hit, mode, space, app):
    return {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": event.get("session_id") or event.get("sessionId"),
            "app": app, "workspace": space, "kind": kind, "question": " ".join(query(q, rules).split())[:300],
            "mode": mode, "ruling": ref(hit), "ruling_text": " ".join(hit["text"].split())[:300],
            "score": hit["score"]}


def write(rows):
    if not rows:
        return
    path = log_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def logged(since):
    try:
        with open(log_path()) as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except OSError:
        return [], {}
    matches = [r for r in rows if "ruling" in r and r["time"][:10] >= since]
    verdicts = {r["match"]: r["verdict"] for r in rows if "verdict" in r}
    return matches, verdicts


def key(r):
    return f"{r['time']} {r['question'][:80]}"


def review(since, out=sys.stdout):
    matches, verdicts = logged(since)
    if not matches:
        out.write(f"No ruling matches logged since {since}.\n")
        return
    out.write("| # | Question | Ruling it matched | Score |\n|---|---|---|---|\n")
    for n, r in enumerate(matches, 1):
        cell = lambda s: (s or "").replace("|", "/")[:160]  # noqa: E731
        mark = f" ({verdicts[key(r)]})" if key(r) in verdicts else ""
        out.write(f"| {n}{mark} | {cell(r['question'])} | {r['ruling']}: {cell(r['ruling_text'])} | {r['score']} |\n")
    judged = [r for r in matches if key(r) in verdicts]
    if judged:
        right = sum(verdicts[key(r)] == "right" for r in judged)
        out.write(f"\n{right} of {len(judged)} judged matches were right.\n")


def mark(since, wrong):
    matches, _ = logged(since)
    write([{"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "match": key(r),
            "verdict": "wrong" if n in wrong else "right"} for n, r in enumerate(matches, 1)])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    week = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
    r = sub.add_parser("review")
    r.add_argument("--since", default=week)
    m = sub.add_parser("mark")
    m.add_argument("--since", default=week)
    m.add_argument("--wrong", default="", help="the numbers of the wrong matches, comma-separated")
    a = p.parse_args(argv)
    if a.cmd == "review":
        review(a.since)
    else:
        mark(a.since, {int(x) for x in a.wrong.split(",") if x.strip()})
        review(a.since)


if __name__ == "__main__":
    main()
