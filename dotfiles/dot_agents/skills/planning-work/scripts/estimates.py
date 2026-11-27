#!/usr/bin/env python3
"""Log agent work items, estimate from their history, and forecast a window by Monte Carlo."""

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MIN_HISTORY = 5
METHODS = ("history", "rounds", "judged")
MINUTES_PER_ROUND = 3.0
# Stop-hook refusals in a row with no new log record before the guard lets the turn end anyway.
GUARD_LIMIT = 3
CREDITS_TIMEOUT = 20
GH_ENV = {"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}
CLOSES = ("end", "drop", "done")
LEFT_OPEN_AFTER = timedelta(days=1)
REASON = re.compile(r"(start|end):(gh-missing|gh-exit-\d{1,3}|timeout|gh-error|bad-json|no-quota|no-figure|not-read|unknown)")


def log_path():
    return Path(os.environ.get("ESTIMATES_LOG") or Path.home() / ".agents" / "state" / "estimates.jsonl")


def run_path():
    return Path(os.environ.get("ESTIMATES_RUN") or Path.home() / ".agents" / "state" / "active-run.json")


def now():
    return datetime.now(timezone.utc).astimezone()


def parse_time(text):
    """An ISO time; one with no zone is taken as local time, so naive and aware records compare."""
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.astimezone()


def append(record):
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(record) + "\n")


def read():
    path = log_path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_credits(payload):
    """Credits used from `gh api /copilot_internal/user`, as (value, None) or (None, reason)."""
    snapshots = payload.get("quota_snapshots") if isinstance(payload, dict) else None
    premium = snapshots.get("premium_interactions") if isinstance(snapshots, dict) else None
    if not isinstance(premium, dict) or premium.get("has_quota") is False:
        return None, "no-quota"
    used = premium.get("credits_used")
    if is_number(used) and used >= 0:
        return used, None
    return None, "no-figure"


def read_credits():
    """The account's credits-used figure, as (value, None) or (None, reason code); never raises."""
    try:
        done = subprocess.run(["gh", "api", "/copilot_internal/user"], capture_output=True, timeout=CREDITS_TIMEOUT, env={**os.environ, **GH_ENV}, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return None, "gh-missing"
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except Exception:  # noqa: BLE001 - a failed read must never stop a stamp
        return None, "gh-error"
    if done.returncode != 0:
        return None, f"gh-exit-{done.returncode}"
    try:
        payload = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return None, "bad-json"
    return parse_credits(payload)


def git_place(cwd=None):
    """The branch and the main checkout's folder where the item starts, so a check log joins to items by branch; {} outside git."""
    def git(*args):
        try:
            done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=5, cwd=cwd, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return {}
    branch = git("symbolic-ref", "--short", "-q", "HEAD")
    return {"repo": str(Path(common).parent)} | ({"branch": branch} if branch else {})


def credits_fields(prefix):
    value, reason = read_credits()
    return {f"credits_at_{prefix}": value} | ({"credits_unknown": f"{prefix}:{reason}"} if reason else {})


def open_start(records, item_id):
    start = None
    for r in records:
        if r.get("id") != item_id:
            continue
        if r["event"] == "start":
            start = r
        elif r["event"] in CLOSES:
            start = None
    return start


def known_reasons(text, fallback="unknown"):
    """The text when it is only reason codes, else the fallback, so no free text reaches the log or the report."""
    tokens = str(text).split()
    return " ".join(tokens) if tokens and all(REASON.fullmatch(t) for t in tokens) else fallback


def debug_roots():
    if os.environ.get("ESTIMATES_DEBUG_ROOTS"):
        return [Path(p) for p in os.environ["ESTIMATES_DEBUG_ROOTS"].split(os.pathsep) if p]
    home = Path.home()
    apps = ("Code", "Code - Insiders")
    return [home / "Library/Application Support" / a / "User/workspaceStorage" for a in apps] + [home / ".config" / a / "User/workspaceStorage" for a in apps]


def chat_log(session):
    for root in debug_roots():
        if not root.is_dir():
            continue
        for workspace in root.iterdir():
            path = workspace / "GitHub.copilot-chat" / "debug-logs" / session / "main.jsonl"
            if path.is_file():
                return path
    return None


def chat_credits(session, since, until):
    """Credits one chat spent between two times, from its own VS Code debug log or Copilot CLI events log, or None when there is neither."""
    path = chat_log(session)
    low, high = since.timestamp() * 1000, until.timestamp() * 1000
    if path is None:
        cli = cli_log(session)
        return cli_credits(cli, low, high) if cli else None
    nano = 0
    with path.open(errors="replace") as f:
        for line in f:
            if '"llm_request"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            usage = (row.get("attrs") or {}).get("copilotUsageNanoAiu")
            if row.get("type") == "llm_request" and is_number(row.get("ts")) and low <= row["ts"] <= high and is_number(usage):
                nano += usage
    return round(nano / 1e9, 2)


def cli_credits(path, low, high):
    nano = 0
    with path.open(errors="replace") as f:
        for line in f:
            if '"session.usage_record"' not in line:
                continue
            try:
                row = json.loads(line)
                at = parse_time(row["timestamp"]).timestamp() * 1000
                usage = row["data"]["usage"]["copilotUsage"]["totalNanoAiu"]
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if row.get("type") == "session.usage_record" and low <= at <= high and is_number(usage):
                nano += usage
    return round(nano / 1e9, 2)


def chat_model(session, until=None):
    """(model, effort) a chat was set to at a time, from its Copilot CLI events log, else (None, None)."""
    path = cli_log(session) if session else None
    if path is None:
        return None, None
    model = effort = None
    with path.open(errors="replace") as f:
        for line in f:
            if '"session.model_change"' not in line:
                continue
            try:
                row = json.loads(line)
                data, at = row["data"], parse_time(row["timestamp"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if until is not None and at > until:
                break
            model, effort = data.get("newModel") or model, data.get("reasoningEffort") or effort
    return model, effort


# Credits are estimated from past items run the same way: model, effort and size first, else model and effort.
CREDIT_TIERS = ((("model", "effort", "size"), 3), (("model", "effort"), MIN_HISTORY))


def credit_history(records, model, effort, size):
    """A credit estimate from past items with the same model, effort and size, else the same model and effort, or None."""
    if not model:
        return None
    want = {"model": model, "effort": effort, "size": size}
    past = [i for i in completed(records) if is_number(i.get("credits_actual")) and i.get("credits_source") == "chat log"]
    for keys, least in CREDIT_TIERS:
        if any(want[k] is None for k in keys):
            continue
        same = [i["credits_actual"] for i in past if all(i.get(k) == want[k] for k in keys)]
        if len(same) >= least:
            return {"credits_estimate": round(percentile(same, 50)), "credits_high": round(percentile(same, 75)), "credits_method": f"history of {len(same)} by {'+'.join(keys)}"}
    return None


QUESTION_TOOLS = ("vscode_askQuestions", "ask_user")


def amc_engine_session(session):
    """The Copilot session behind an AMC chat id, which item sessions inside AMC log as their session, or None."""
    home = Path(os.environ.get("AMC_HOME") or Path.home() / "Library/Application Support/amc-stable")
    try:
        import sqlite3
        with sqlite3.connect(f"file:{home / 'amc.db'}?mode=ro", uri=True) as db:
            row = db.execute("SELECT vendor_session_id FROM sessions WHERE id = ?", (session,)).fetchone()
    except Exception:
        return None
    return row[0] if row and row[0] else None


def cli_root():
    return Path(os.environ.get("ESTIMATES_CLI_SESSIONS") or Path.home() / ".copilot" / "session-state")


def hook_session(session):
    """The id a Stop hook names for a chat given by either of its ids: an AMC chat id becomes its Copilot session."""
    return amc_engine_session(session) or session


def own_session():
    """This shell's chat as its Stop hook names it: the Copilot CLI's own id (AMC runs the CLI), else AMC's chat id mapped to its Copilot session."""
    if os.environ.get("COPILOT_AGENT_SESSION_ID"):
        return os.environ["COPILOT_AGENT_SESSION_ID"]
    amc = os.environ.get("AMC_SESSION_ID")
    return hook_session(amc) if amc else None


def has_chat_log(session):
    return chat_log(session) is not None or (cli_root() / session / "events.jsonl").is_file()


def cli_log(session):
    root = cli_root()
    if (root / session / "events.jsonl").is_file():
        return root / session / "events.jsonl"
    engine = amc_engine_session(session)
    return root / engine / "events.jsonl" if engine and (root / engine / "events.jsonl").is_file() else None


def cli_question_spans(path):
    """(start, end) in epoch ms of each question-tool call in a Copilot CLI session's events log (the CLI, and AMC, which runs it)."""
    opened, spans = {}, []
    with path.open(errors="replace") as f:
        for line in f:
            if '"tool.execution_' not in line:
                continue
            try:
                row = json.loads(line)
                data, at = row.get("data") or {}, parse_time(row["timestamp"]).timestamp() * 1000
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if row.get("type") == "tool.execution_start" and data.get("toolName") in QUESTION_TOOLS:
                opened[data.get("toolCallId")] = at
            elif row.get("type") == "tool.execution_complete" and data.get("toolCallId") in opened:
                spans.append((opened.pop(data["toolCallId"]), at))
    return spans


def vscode_question_spans(path):
    spans = []
    with path.open(errors="replace") as f:
        for line in f:
            if '"tool_call"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") == "tool_call" and row.get("name") in QUESTION_TOOLS and is_number(row.get("ts")) and is_number(row.get("dur")):
                spans.append((row["ts"], row["ts"] + row["dur"]))
    return spans


def question_waits(session, since, until):
    """Minutes each question-tool call waited on the owner between two times, from the chat's VS Code debug log or its Copilot CLI events log, or None when there is neither."""
    path = chat_log(session)
    spans = vscode_question_spans(path) if path else (cli_question_spans(cli) if (cli := cli_log(session)) else None)
    if spans is None:
        return None
    low, high = since.timestamp() * 1000, until.timestamp() * 1000
    return [w / 60_000 for a, b in spans if (w := min(high, b) - max(low, a)) > 0]


def end_paused(start, at):
    if not start.get("session"):
        return {}
    waits = question_waits(start["session"], parse_time(start["at"]), at) or []
    asked = sum(1 for w in waits if w >= 1 / 60)
    return {"paused_min": round(sum(waits), 2), "questions": asked} if round(sum(waits), 2) else {}


def repause(records, at):
    """Pause records for finished chat items whose end left out the time their questions waited."""
    starts, fixed, added = {}, {r.get("for") for r in records if r.get("event") == "pause"}, []
    for r in records:
        if r["event"] == "start":
            starts[r["id"]] = r
        elif r["event"] == "end" and r["id"] in starts:
            s = starts.pop(r["id"])
            if is_number(r.get("paused_min")) or r["at"] in fixed or not s.get("session"):
                continue
            paused = end_paused(s, parse_time(r["at"]))
            if paused:
                added.append({"event": "pause", "id": r["id"], "for": r["at"]} | paused | {"at": at.isoformat()})
    return added


def end_credits(start, at=None):
    fields = credits_fields("end")
    if start.get("session"):
        spent = chat_credits(start["session"], parse_time(start["at"]), at or now())
        if spent is not None:
            return fields | {"credits_actual": spent, "credits_source": "chat log"}
    before, after = start.get("credits_at_start"), fields["credits_at_end"]
    if is_number(before) and is_number(after):
        return fields | {"credits_actual": round(after - before, 2)}
    started = start.get("credits_unknown")
    started = known_reasons(started, "start:unknown") if started else ("" if is_number(before) else "start:not-read")
    if started and not started.startswith("start:"):
        started = "start:unknown"
    reasons = [started, fields.get("credits_unknown", "")]
    return {"credits_at_end": after, "credits_actual": None, "credits_unknown": " ".join(r for r in reasons if r)}


def completed(records):
    items, starts, ended = [], {}, {}
    for r in records:
        if r["event"] == "done":
            items.append(r)
        elif r["event"] == "start":
            starts[r["id"]] = r
        elif r["event"] == "end" and r["id"] in starts:
            s = starts.pop(r["id"])
            minutes = (parse_time(r["at"]) - parse_time(s["at"])).total_seconds() / 60
            paused = r["paused_min"] if is_number(r.get("paused_min")) else 0
            item = {k: v for k, v in s.items() if k != "credits_unknown"}
            item |= {"event": "done", "actual": round(max(0, minutes - paused), 1), "wall_min": round(minutes, 1), "started": s["at"], "at": r["at"]}
            item |= {k: r[k] for k in ("credits_actual", "credits_unknown", "credits_source", "paused_min", "questions") if k in r}
            items.append(item)
            ended[(r["id"], r["at"])] = item
        elif r["event"] == "pause" and (item := ended.get((r["id"], r.get("for")))) and "paused_min" not in item and is_number(r.get("paused_min")):
            item |= {"actual": round(max(0, item["wall_min"] - r["paused_min"]), 1), "paused_min": r["paused_min"]} | ({"questions": r["questions"]} if "questions" in r else {})
        elif r["event"] == "how" and (item := ended.get((r["id"], r.get("for")))):
            item |= {k: r[k] for k in ("model", "effort", "size") if r.get(k) and not item.get(k)}
        elif r["event"] == "drop":
            if starts.pop(r["id"], None) is None:
                last = next((n for n in range(len(items) - 1, -1, -1) if items[n]["id"] == r["id"]), None)
                if last is not None:
                    del items[last]
    return prefer_imported(items)


def prefer_imported(items):
    """An id with an imported row counts once, as that row; the hand-logged row only lends its estimate and method."""
    imported = {i["id"] for i in items if i.get("imported")}
    hand = {}
    for i in items:
        if not i.get("imported") and i["id"] in imported:
            hand[i["id"]] = i
    out = []
    for i in items:
        if i.get("imported"):
            h = hand.get(i["id"])
            if h and is_number(h.get("estimate")):
                i = i | {"estimate": h["estimate"], "method": h.get("method", "judged")}
            out.append(i)
        elif i["id"] not in imported:
            out.append(i)
    return out


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def recent(items, days):
    cutoff = now() - timedelta(days=days)
    return [i for i in items if parse_time(i["at"]) >= cutoff]


def velocities(items, method):
    return [i["estimate"] / i["actual"] for i in items
            if i.get("estimate") and i["actual"] > 0 and i.get("method", "judged") == method]


def kind_estimate(items, kind):
    actuals = [i["actual"] for i in items if i["kind"] == kind]
    if len(actuals) < MIN_HISTORY:
        return {"kind": kind, "n": len(actuals), "guess": True}
    return {"kind": kind, "n": len(actuals), "p50": percentile(actuals, 50), "p90": percentile(actuals, 90), "guess": False}


def rounds_estimate(rounds, risk):
    return {"rounds": rounds, "risk": risk, "estimate": round(rounds * risk * MINUTES_PER_ROUND, 1), "method": "rounds"}


def check_after(plan):
    seen = set()
    for item in plan:
        for dep in item.get("after", []):
            if dep not in seen:
                known = any(other["id"] == dep for other in plan)
                raise ValueError(f"item {item['id']} waits for {dep}, " + ("which comes later in the plan" if known else "which is not in the plan"))
        seen.add(item["id"])


def schedule(plan, minutes, slots):
    """Greedy list scheduling: a free lane takes the first ready item in plan order; blocked items hold no lane."""
    lanes = {"slot": [0.0] * slots, "chat": [0.0]}
    finished = {}
    pending = list(range(len(plan)))
    t = 0.0
    while pending:
        started = True
        while started:
            started = False
            for i in pending:
                item = plan[i]
                if any(finished.get(d, float("inf")) > t for d in item.get("after", [])):
                    continue
                if item.get("slot") is False:
                    pool = None
                else:
                    pool = "slot" if slots == 1 or item["kind"].startswith("worker-") else "chat"
                lane = None
                if pool:
                    lane = next((n for n, free in enumerate(lanes[pool]) if free <= t), None)
                    if lane is None:
                        continue
                finished[item["id"]] = t + minutes[i]
                if pool:
                    lanes[pool][lane] = t + minutes[i]
                pending.remove(i)
                started = True
                break
        if pending:
            t = min(e for e in finished.values() if e > t)
    return finished


def forecast(plan, window, items, runs=1000, seed=None, slots=1):
    if slots < 1:
        raise ValueError("slots must be at least 1")
    check_after(plan)
    rng = random.Random(seed)
    actuals = {}
    for i in items:
        actuals.setdefault(i["kind"], []).append(i["actual"])
    pools = {m: velocities(items, m) for m in METHODS}
    totals, fits, sequentials = [], [], []
    for _ in range(runs):
        minutes_by_item = []
        for item in plan:
            kind_actuals = actuals.get(item["kind"], [])
            pool = pools[item["method"]]
            if item["method"] == "history" and len(kind_actuals) >= MIN_HISTORY:
                minutes = rng.choice(kind_actuals)
            else:
                minutes = item["estimate"] / rng.choice(pool if len(pool) >= MIN_HISTORY else [1.0])
            minutes_by_item.append(minutes)
        summed = sum(minutes_by_item)
        ends = list(schedule(plan, minutes_by_item, slots).values())
        totals.append(max(ends, default=0.0))
        fits.append(sum(e <= window for e in ends))
        sequentials.append(summed)
    return {
        "items": len(plan),
        "history": len(items),
        "slots": slots,
        "total_p50": round(percentile(totals, 50), 1),
        "total_p90": round(percentile(totals, 90), 1),
        "sequential_p50": round(percentile(sequentials, 50), 1),
        "fit_p50": percentile(fits, 50),
        "fit_p10": percentile(fits, 10),
        "chance_all_fit": round(sum(t <= window for t in totals) / runs, 2),
    }


def daily_counts(items, days, today, kinds=None):
    """Items finished per local calendar day over the last `days` full days before `today`, zero days
    included; the range starts no earlier than the first logged item, so days before the log are not zeros."""
    chosen = [i for i in items if (i["kind"] in kinds if kinds else not i.get("imported"))]
    if not chosen:
        return []
    first = min(parse_time(i["at"]).astimezone().date() for i in chosen)
    start = max(today - timedelta(days=days), first)
    counts = {start + timedelta(days=n): 0 for n in range((today - start).days)}
    for i in chosen:
        day = parse_time(i["at"]).astimezone().date()
        if day in counts:
            counts[day] += 1
    return [counts[d] for d in sorted(counts)]


def throughput(counts, items, runs=1000, seed=None):
    """Days to finish `items` more, by drawing past days' finished-item counts with replacement."""
    if not any(counts):
        raise ValueError("no finished items in the history window (today is not counted)")
    rng = random.Random(seed)
    needed = []
    for _ in range(runs):
        done = days = 0
        while done < items:
            done += rng.choice(counts)
            days += 1
        needed.append(days)
    return {
        "items": items,
        "history_days": len(counts),
        "zero_days": counts.count(0),
        "finished_in_history": sum(counts),
        "guess": len(counts) < MIN_HISTORY,
        "days_p50": percentile(needed, 50),
        "days_p85": percentile(needed, 85),
        "days_p95": percentile(needed, 95),
    }


JUDGED = {"t_diag": 10.0, "a": 0.1, "t_owner": 5.0, "w": 10.0, "c_retry": 1.0, "t_rerun": 15.0, "t_block": 0.0, "merge_share": 0.5}


def debt_tests(register):
    """Open and follow-up debt rows by each test their `[tests: <file> > <title>; ...]` mark names."""
    rows = {}
    for line in register.splitlines():
        cells = [c.strip() for c in line.split("|")]
        mark = re.search(r"\[tests: ([^\]]*)\]", line)
        if len(cells) < 3 or not re.fullmatch(r"TD-\d+", cells[1]) or not mark or cells[-2] not in ("open", "follow-up"):
            continue
        for test in re.split(r"; (?=\S+ > )", mark.group(1)):
            rows.setdefault(test, []).append(cells[1])
    return rows


def read_checks(path, days, at):
    cutoff = at - timedelta(days=days)
    checks = []
    for line in Path(path).read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("levels"), dict) and isinstance(r.get("at"), str) and parse_time(r["at"]) >= cutoff:
            checks.append(r)
    return sorted(checks, key=lambda r: parse_time(r["at"]))


def span_minutes(since, until):
    return (parse_time(until) - parse_time(since)).total_seconds() / 60


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def interest(checks, items, debt, days, at, judged=None):
    """Each failing or retried test's weekly interest, `N x (p_fail x C_fail + p_retry x C_retry)`, with every input marked measured or judged; then the same per debt row."""
    judged = JUDGED | (judged or {})
    weeks = max(1, min(days * 1440, span_minutes(checks[0]["at"], at.isoformat()))) / 10080 if checks else days / 7
    seen = {}
    for index, r in enumerate(checks):
        for level, result in r["levels"].items():
            if level.startswith("quarantine:") or not isinstance(result, dict):
                continue
            for kind in ("failed", "flaky"):
                for t in result.get(kind) or []:
                    seen.setdefault((level, t["file"], t["title"]), {"failed": set(), "flaky": set()})[kind].add(index)
    tests = []
    for (level, file, title), hit in seen.items():
        ran = [i for i, r in enumerate(checks) if i in hit["failed"] | hit["flaky"] or (isinstance(r["levels"].get(level), dict) and file in (r["levels"][level].get("files") or []))]
        lengths = [span_minutes(checks[i]["started"], checks[i]["at"]) for i in ran if checks[i].get("started")]
        waits, blocked = [], set()
        for i in sorted(hit["failed"]):
            r = checks[i]
            lane = r.get("branch") or r.get("lane")
            after = next((c for c in checks[i + 1:] if c.get("passed") and (c.get("branch") or c.get("lane")) == lane and c.get("repo") == r.get("repo")), None)
            if after:
                waits.append(span_minutes(r["at"], after["at"]))
            for item in items:
                if item.get("branch") == lane and item.get("repo") == r.get("repo") and item.get("started") and parse_time(item["started"]) <= parse_time(r["at"]) <= parse_time(item["at"]):
                    blocked.add(item["id"])
        inputs = {
            "checks_a_week": len(ran) / weeks,
            "p_fail": len(hit["failed"]) / len(ran),
            "p_retry": len(hit["flaky"]) / len(ran),
        }
        merges = [checks[i]["merge"] for i in hit["failed"] if isinstance(checks[i].get("merge"), bool)]
        if merges:
            inputs["merge_share"] = sum(merges) / len(merges)
        measured = list(inputs)
        if lengths:
            inputs["t_rerun"] = median(lengths)
            measured.append("t_rerun")
        if waits:
            inputs["t_block"] = median(waits)
            measured.append("t_block")
        values = judged | inputs
        c_fail = values["t_rerun"] + values["t_diag"] + values["a"] * values["w"] * values["t_owner"] + values["merge_share"] * values["t_block"]
        weekly = values["checks_a_week"] * (values["p_fail"] * c_fail + values["p_retry"] * values["c_retry"])
        name = f"{file} > {title}"
        tests.append({"level": level, "test": name, "debt_rows": debt.get(name, []), "failed": len(hit["failed"]), "flaky": len(hit["flaky"]), "ran": len(ran)}
                     | {k: round(v, 3) for k, v in inputs.items()}
                     | {"items_blocked": sorted(blocked), "measured": measured, "judged": sorted(k for k in judged if k not in inputs), "interest": round(weekly, 1)})
    tests.sort(key=lambda t: -t["interest"])
    rows = {}
    for name, ids in debt.items():
        for row in ids:
            rows.setdefault(row, {"row": row, "tests": 0, "tests_seen": 0, "items_blocked": set(), "interest": 0.0})["tests"] += 1
    for t in tests:
        for row in t["debt_rows"]:
            rows[row]["tests_seen"] += 1
            rows[row]["items_blocked"] |= set(t["items_blocked"])
            rows[row]["interest"] += t["interest"]
    ranked = sorted(({**r, "items_blocked": sorted(r["items_blocked"]), "interest": round(r["interest"], 1)} for r in rows.values()), key=lambda r: -r["interest"])
    return {"checks": len(checks), "weeks": round(weeks, 2), "judged": judged, "tests": tests, "rows": ranked}


def report(items, logged=None):
    if not items:
        return {"n": 0}
    judged = [i for i in items if is_number(i.get("estimate"))]
    est = sum(i["estimate"] for i in judged)
    act = sum(i["actual"] for i in items)
    within = sum(abs(i["actual"] - i["estimate"]) <= 0.25 * i["actual"] for i in judged)
    by_kind = {}
    for i in items:
        by_kind[i["kind"]] = round(by_kind.get(i["kind"], 0) + i["actual"], 1)
    features = sum(i["actual"] for i in items if i["kind"] == "feature" or i.get("serves"))
    return {
        "n": len(items),
        "estimated": round(est, 1),
        "actual": round(act, 1),
        "estimate_over_actual": round(est / sum(i["actual"] for i in judged), 2) if judged and sum(i["actual"] for i in judged) else None,
        "within_25_percent": within,
        "features_with_enablers_share": round(features / act, 2) if act else None,
        "minutes_by_kind": {k: {"minutes": v, "share": round(v / act, 2) if act else None} for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1])},
        "credits": credits_report(items, logged),
    }


def running(records, at):
    """Items started and not yet ended, dropped or added, as windows that run until `at`."""
    starts = {}
    for r in records:
        if r["event"] == "start":
            starts[r["id"]] = r
        elif r["event"] in CLOSES:
            starts.pop(r["id"], None)
    return [{**s, "started": s["at"], "at": at.isoformat()} for s in starts.values()]


def left_open(records, at):
    """Items started more than LEFT_OPEN_AFTER before `at` and never closed: every later item overlaps them."""
    return [{"id": s["id"], "run": s.get("run", ""), "started": s["started"]}
            for s in running(records, at) if at - parse_time(s["started"]) > LEFT_OPEN_AFTER]


def window(item):
    return (parse_time(item["started"]), parse_time(item["at"])) if item.get("started") else None


def overlaps(items, logged):
    """For each item, the ids of other logged items, from any run, whose start-to-end window overlaps its own."""
    found = []
    for item in items:
        mine = window(item)
        if item.get("credits_source") in ("log", "chat log"):
            found.append([])
            continue
        others = [(o, window(o)) for o in logged if o is not item and not (o.get("id") == item.get("id") and o.get("started") == item.get("started"))]
        found.append([o.get("id") for o, theirs in others if mine and theirs and mine[0] < theirs[1] and theirs[0] < mine[1]])
    return found


def credits_report(items, logged=None):
    rows, crossed = [], overlaps(items, items if logged is None else logged)
    for i, others in zip(items, crossed):
        row = {"id": i.get("id"), "kind": i.get("kind"), "minutes_estimate": i.get("estimate"), "credits_source": i.get("credits_source", "account counter"), "minutes_actual": i["actual"], "credits_estimate": i.get("credits_estimate"), "credits_actual": i.get("credits_actual")}
        if i.get("credits_unknown"):
            row["credits_unknown"] = known_reasons(i["credits_unknown"])
        if others:
            row["overlaps"] = others
        rows.append(row)
    estimated = [r["credits_estimate"] for r in rows if is_number(r["credits_estimate"])]
    actual = [r["credits_actual"] for r in rows if is_number(r["credits_actual"])]
    return {
        "items": rows,
        "estimated": round(sum(estimated), 2) if estimated else None,
        "actual": round(sum(actual), 2) if actual else None,
        "items_estimated": len(estimated),
        "items_measured": len(actual),
        "items_overlapping": sum(bool(o) for o in crossed),
    }


WORKER_KINDS = {"build": "worker-build", "fix": "worker-fix", "review": "worker-review", "rereview": "worker-review", "research": "worker-research"}


def mine_path():
    return Path(os.environ.get("MINE_PY") or Path(__file__).resolve().parents[2] / "orchestrator-workers" / "scripts" / "mine.py")


def worker_records(run_dir, mined, logged):
    """`done` records for a run folder's worker rounds, from mine.py's JSON; credits are the round's own, from its log."""
    seen = {(r.get("run"), r["id"]) for r in logged}
    run = Path(run_dir).name
    out = []
    for r in mined.get("rounds", []):
        kind = WORKER_KINDS.get(r.get("kind"))
        if not kind or (run, r["name"]) in seen or not is_number(r.get("wall_min")):
            continue
        started = parse_time(r["start"])
        active = r["active_min"] if is_number(r.get("active_min")) else r["wall_min"]
        credits = r.get("credits")
        record = {"event": "done", "id": r["name"], "kind": kind, "estimate": None, "actual": round(active, 1), "wall_min": round(r["wall_min"], 1), "method": "history", "serves": "", "run": run, "imported": True, "credits_source": "log", "started": started.isoformat(), "at": (started + timedelta(minutes=active)).isoformat()}
        record |= {"credits_actual": round(credits, 2)} if is_number(credits) else {"credits_actual": None, "credits_unknown": "not-read"}
        out.append(record)
    return out


def import_run(run_dir):
    done = subprocess.run([sys.executable, "-B", str(mine_path()), str(run_dir), "--json"], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        return None
    records = worker_records(run_dir, json.loads(done.stdout.decode("utf-8")), completed(read()))
    for record in records:
        append(record)
    return records


def kinds_table(items):
    lines = ["| Kind | Items | P50 (min) | P90 (min) |", "| --- | --- | --- | --- |"]
    for kind in sorted({i["kind"] for i in items}):
        actuals = [i["actual"] for i in items if i["kind"] == kind]
        lines.append(f"| {kind} | {len(actuals)} | {percentile(actuals, 50):g} | {percentile(actuals, 90):g} |")
    return "\n".join(lines)


def until_time(text, at):
    """An ISO time, or a clock time HH:MM taken as its next occurrence after `at`."""
    if ":" in text and len(text) <= 5:
        hour, minute = (int(part) for part in text.split(":"))
        moment = at.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return moment if moment > at else moment + timedelta(days=1)
    return parse_time(text)


def runs_dir():
    return Path(os.environ.get("ESTIMATES_RUNS") or run_path().with_name("active-runs"))


def session_file(session):
    return runs_dir() / (re.sub(r"[^\w.-]", "_", session) + ".json")


def armed():
    """Every armed run as (path, run), one file per chat and then the single file runs were armed in before;
    a file that cannot be read goes to the errors instead."""
    runs, errors = [], []
    paths = sorted(runs_dir().glob("*.json")) if runs_dir().is_dir() else []
    for path in [*paths, run_path()]:
        if not path.exists():
            continue
        try:
            runs.append((path, json.loads(path.read_text())))
        except (OSError, ValueError) as error:
            errors.append(f"{path.name}: {error}")
    return runs, errors


def pick(session=None):
    """The (path, run) a command acts on, or None, and every armed run: the chat's own when --session is given,
    else the single file of old, else the only run armed."""
    runs, _ = armed()
    if session:
        mine = [pr for pr in runs if isinstance(pr[1], dict) and pr[1].get("session") == session][:1]
    else:
        mine = [pr for pr in runs if pr[0] == run_path()] or runs
    return (mine[0] if len(mine) == 1 else None), runs


def unpicked(runs):
    if not runs:
        return "no armed run"
    sessions = ", ".join(str(r.get("session")) if isinstance(r, dict) else p.name for p, r in runs)
    return f"{len(runs)} runs are armed; pass --session with one of: {sessions}"


def acting_session(given):
    """The chat block and disarm act on: --session as its hook names it, else this shell's chat when it has a run, else None."""
    if given:
        return hook_session(given)
    own = own_session()
    return own if own and any(isinstance(r, dict) and r.get("session") == own for _, r in armed()[0]) else None


def prune(at):
    """Delete the runs whose stop time has passed; the guard ignores them, so they only pile up."""
    for path, run in armed()[0]:
        try:
            if path != run_path() and parse_time(run["until"]) <= at:
                path.unlink(missing_ok=True)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue


def load_run(session=None):
    choice, _ = pick(session)
    return choice[1] if choice else None


def save_run(path, run):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, indent=1))


SESSION_FIELDS = ("sessionId", "session_id", "transcript_path", "transcriptPath")


def session_text(payload):
    payload = payload or {}
    own = payload.get("sessionId") or payload.get("session_id")
    if own:
        # A worker's stop names its parent's log path, so only its own id may match.
        return str(own)
    return " ".join(str(payload.get(field) or "") for field in SESSION_FIELDS)


def guard_decision(run, records, at, payload=None):
    """The reason the agent must keep working, or None to let the turn end; also returns the run to save."""
    if not run or run.get("blocked") or at >= parse_time(run["until"]):
        return None, run
    if not run.get("session") or run["session"] not in session_text(payload):
        return None, run
    finished = {r["id"] for r in records if r["event"] in ("end", "done", "drop")}
    left = [i for i in run.get("planned") or [] if i not in finished]
    if run.get("planned") and not left:
        return None, run
    progressed = run.get("seen") != len(records)
    blocks = 1 if progressed else run.get("blocks", 0) + 1
    if blocks > GUARD_LIMIT:
        return None, {**run, "blocks": 0, "seen": len(records)}
    stop = parse_time(run["until"]).strftime("%H:%M")
    what = f"{len(left)} planned items are not done (next: {left[0]})" if left else "items may remain"
    reason = (
        f"Run {run['run']} is armed until {stop} and {what}. Do not end the turn: put any question that blocks "
        "nothing in the session memory for the final report, and take the next item. Only if something blocks "
        f"every remaining item, run `estimates.py block --session {run['session']} --reason \"...\"` first; at the "
        f"wrap-up, `estimates.py disarm --session {run['session']}`."
    )
    return reason, {**run, "blocks": blocks, "seen": len(records)}


def guard(payload=None):
    """The Stop hook: prints a block decision while this chat's armed run has work left; fails open on any error."""
    try:
        runs, errors = armed()
        text = session_text(payload)
        path, run = next(((p, r) for p, r in runs if r.get("session") and r["session"] in text), (None, None))
        if run is None and errors:
            return {"systemMessage": f"Run guard: not checked ({'; '.join(errors)})"}
        reason, run = guard_decision(run, read(), now(), payload)
        if path is not None and run is not None:
            save_run(path, run)
        with run_path().with_name("run-guard.log").open("a") as log:
            log.write(json.dumps({"at": now().isoformat(), "fields": sorted(payload or {}), "session": session_text(payload)[-160:], "blocked": reason is not None}) + "\n")
    except Exception as error:  # noqa: BLE001 - a broken guard must never trap the agent
        return {"systemMessage": f"Run guard: not checked ({error})"}
    if reason is None:
        return None
    return {"decision": "block", "reason": reason, "hookSpecificOutput": {"hookEventName": "Stop", "decision": "block", "reason": reason}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("start", help="stamp the start of an item")
    p.add_argument("--id", required=True)
    p.add_argument("--kind", required=True)
    p.add_argument("--estimate", type=float, required=True, help="minutes")
    p.add_argument("--method", required=True, choices=METHODS, help="how the estimate was made")
    p.add_argument("--serves", default="", help="id of the planned feature this enabler makes possible or faster")
    p.add_argument("--run", default="")
    p.add_argument("--credits", type=float, default=None, help="estimated credits the item spends; default from past items run on the same model, effort and size")
    p.add_argument("--size", choices=("S", "M", "L"), default=None, help="the item's size label")
    p.add_argument("--model", default=None, help="default the chat's model, read from its log")
    p.add_argument("--effort", default=None, help="default the chat's reasoning effort, read from its log")
    p.add_argument("--session", default=None, help="the chat's id (AMC's is mapped to its Copilot session), so end takes the item's credits from that chat's own log; default the armed run's, else this shell's chat")
    p = sub.add_parser("end", help="stamp the end of an item")
    p.add_argument("--id", required=True)
    p = sub.add_parser("drop", help="close an item another item covered, or one logged by mistake, so no history counts it")
    p.add_argument("--id", required=True)
    p.add_argument("--reason", required=True, help="for example: covered by <id>")
    sub.add_parser("repause", help="log the question waits that finished chat items left out of their worked minutes")
    p = sub.add_parser("add", help="record a finished item whose actual is already known")
    p.add_argument("--id", required=True)
    p.add_argument("--kind", required=True)
    p.add_argument("--estimate", type=float, required=True)
    p.add_argument("--actual", type=float, required=True)
    p.add_argument("--method", required=True, choices=METHODS)
    p.add_argument("--serves", default="")
    p.add_argument("--at", default=None, help="ISO time it ended; default now")
    p.add_argument("--run", default="")
    p = sub.add_parser("import-run", help="log a worker run folder's builds, fixes, reviews and research as worker-* items, with credits from each worker's own log")
    p.add_argument("run_dir")
    p = sub.add_parser("estimate", help="P50 and P90 for a kind from the log, or minutes for a count of rounds")
    p.add_argument("--kind")
    p.add_argument("--rounds", type=int, help="think-write-run-verify cycles the item needs")
    p.add_argument("--risk", type=float, default=1.0, help="1.0 known ground to 2.0 many unknowns")
    p.add_argument("--days", type=int, default=180)
    p = sub.add_parser("forecast", help="Monte Carlo forecast of a plan against a window")
    p.add_argument("--plan", required=True, help="JSON list of {id, what, kind, estimate, method[, after, slot]}; what = one line saying what the item is")
    p.add_argument("--window", type=float, required=True, help="minutes until the stop time")
    p.add_argument("--runs", type=int, default=1000)
    p.add_argument("--days", type=int, default=180)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--slots", type=int, default=1, help="worker slots running at once; 1 forecasts every item in sequence")
    p = sub.add_parser("throughput", help="days to finish N more items, from items finished per day, zero days included")
    p.add_argument("--items", type=int, required=True, help="items left to finish")
    p.add_argument("--kind", action="append", default=None, help="count only this kind; repeat for more; default every kind except imported worker rounds")
    p.add_argument("--days", type=int, default=28, help="full days of history before today")
    p.add_argument("--runs", type=int, default=1000)
    p.add_argument("--seed", type=int, default=None)
    p = sub.add_parser("report", help="estimate against actual for one run, or all")
    p.add_argument("--run", default=None)
    p = sub.add_parser("kinds", help="markdown table of measured pace per kind")
    p.add_argument("--days", type=int, default=180)
    p = sub.add_parser("interest", help="weekly interest of each failing or retried test and each debt row naming one, from a check log, with inputs marked measured or judged")
    p.add_argument("--checks", required=True, help="JSON lines, one check each: at, started, passed, merge, repo, branch or lane, levels {name: {files, failed, flaky}} holding {file, title} tests")
    p.add_argument("--debt", default=None, help="debt register whose open rows name tests in a [tests: <file> > <title>; ...] mark")
    p.add_argument("--days", type=int, default=28)
    p.add_argument("--judge", action="append", default=[], metavar="NAME=VALUE", help=f"replace a judged input; defaults {JUDGED}")
    p = sub.add_parser("arm", help="start the run guard: a Stop hook keeps the agent working until the stop time")
    p.add_argument("--run", required=True)
    p.add_argument("--until", required=True, help="stop time, HH:MM (its next occurrence) or ISO")
    p.add_argument("--session", default=None, help="the chat's id, default this shell's chat (AMC's is mapped to its Copilot session); other agent sessions load the same hook and must not be held")
    p.add_argument("--plan", default=None, help="plan JSON; the guard lets the turn end once every item in it is done")
    p = sub.add_parser("block", help="a blocker stops every remaining item: let the turn end until the next start")
    p.add_argument("--reason", required=True)
    p.add_argument("--session", default=None, help="the chat's id; default this shell's chat when it has a run")
    p = sub.add_parser("disarm", help="end the run guard at the wrap-up")
    p.add_argument("--session", default=None, help="the chat's id; default this shell's chat when it has a run")
    sub.add_parser("guard", help="the Stop hook's check; reads the hook's JSON on stdin")
    args = parser.parse_args(argv)
    if getattr(args, "session", None) is not None and not args.session.strip():
        print("--session is empty: leave it out so the chat is found from the shell, or pass the chat's id", file=sys.stderr)
        return 2

    if args.command == "start":
        if args.run and not args.kind.startswith("worker-"):
            busy = [s["id"] for s in running(read(), now()) if s.get("run") == args.run and s["id"] != args.id and not str(s.get("kind", "")).startswith("worker-")]
            if busy:
                print(f"{', '.join(busy)} is still open in run {args.run}: end or drop it before starting {args.id}", file=sys.stderr)
                return 1
        credits = credits_fields("start")
        session = (hook_session(args.session) if args.session else None) or next((r.get("session") for _, r in armed()[0] if isinstance(r, dict) and args.run and r.get("run") == args.run and r.get("session")), None) or own_session()
        model, effort = chat_model(session, now())
        how = {k: v for k, v in (("model", args.model or model), ("effort", args.effort or effort), ("size", args.size)) if v}
        guess = None if args.credits is not None else credit_history(read(), how.get("model"), how.get("effort"), how.get("size"))
        record = {"event": "start", "id": args.id, "kind": args.kind, "estimate": args.estimate, "method": args.method, "serves": args.serves, "run": args.run} | how | (guess or {"credits_estimate": args.credits}) | credits | ({"session": session} if session else {}) | git_place() | {"at": now().isoformat()}
        append(record)
        targets = [pr for pr in armed()[0] if isinstance(pr[1], dict) and pr[1].get("run") == args.run] if args.run else [c for c in [pick()[0]] if c]
        for path, run in targets:
            if run.get("blocked"):
                save_run(path, {k: v for k, v in run.items() if k not in ("blocked", "blockedAt")})
        shown = ("id", "kind", "estimate", "method", "model", "effort", "size", "credits_estimate", "credits_high", "credits_method", "credits_at_start", "credits_unknown", "branch")
        print(json.dumps({k: record[k] for k in shown if k in record} | {"started": record["at"]}))
    elif args.command == "end":
        start = open_start(read(), args.id)
        at = now()
        append({"event": "end", "id": args.id} | (end_credits(start, at) | end_paused(start, at) if start else {}) | {"at": at.isoformat()})
        done = [i for i in completed(read()) if i["id"] == args.id]
        if not done:
            print(f"no open start for {args.id}", file=sys.stderr)
            return 1
        shown = ("id", "kind", "estimate", "actual", "wall_min", "paused_min", "questions", "credits_estimate", "credits_actual", "credits_source", "credits_unknown")
        print(json.dumps({k: done[-1][k] for k in shown if k in done[-1]}))
    elif args.command == "repause":
        added = repause(read(), now())
        for record in added:
            append(record)
        print(json.dumps({"items": len(added), "paused_min": round(sum(r["paused_min"] for r in added), 1)}))
    elif args.command == "drop":
        append({"event": "drop", "id": args.id, "reason": args.reason, "at": now().isoformat()})
        print(json.dumps({"id": args.id, "dropped": args.reason}))
    elif args.command == "add":
        append({"event": "done", "id": args.id, "kind": args.kind, "estimate": args.estimate, "actual": args.actual, "method": args.method, "serves": args.serves, "run": args.run, "at": (parse_time(args.at) if args.at else now()).isoformat()})
    elif args.command == "import-run":
        records = import_run(args.run_dir)
        if records is None:
            print("mine.py failed on that run folder", file=sys.stderr)
            return 1
        print(json.dumps({"imported": len(records), "kinds": sorted({r["kind"] for r in records})}))
    elif args.command == "estimate":
        if args.rounds is not None:
            print(json.dumps(rounds_estimate(args.rounds, args.risk)))
        elif args.kind:
            print(json.dumps(kind_estimate(recent(completed(read()), args.days), args.kind)))
        else:
            print("give --kind or --rounds", file=sys.stderr)
            return 2
    elif args.command == "forecast":
        plan = json.loads(Path(args.plan).read_text())
        if any(item.get("method") not in METHODS for item in plan):
            print(f"every plan item needs a method: {', '.join(METHODS)}", file=sys.stderr)
            return 2
        try:
            result = forecast(plan, args.window, recent(completed(read()), args.days), args.runs, args.seed, args.slots)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        print(json.dumps(result))
    elif args.command == "throughput":
        if args.items < 1 or args.days < 1 or args.runs < 1:
            print("--items, --days and --runs must be at least 1", file=sys.stderr)
            return 2
        counts = daily_counts(completed(read()), args.days, now().date(), args.kind)
        try:
            result = throughput(counts, args.items, args.runs, args.seed)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        print(json.dumps(result))
    elif args.command == "report":
        records = read()
        logged = completed(records)
        items = [i for i in logged if args.run is None or i.get("run") == args.run]
        at = now()
        logged += running(records, at)
        print(json.dumps(report(items, logged) | {"left_open": left_open(records, at)}, indent=2))
    elif args.command == "kinds":
        print(kinds_table(recent(completed(read()), args.days)))
    elif args.command == "interest":
        judged = {}
        for pair in args.judge:
            name, _, value = pair.partition("=")
            try:
                judged[name] = float(value)
            except ValueError:
                judged[name] = None
            if name not in JUDGED or not is_number(judged[name]):
                print(f"--judge takes NAME=VALUE with NAME one of {', '.join(JUDGED)}", file=sys.stderr)
                return 2
        try:
            at = now()
            checks = read_checks(args.checks, args.days, at)
            debt = debt_tests(Path(args.debt).read_text()) if args.debt else {}
        except OSError as e:
            print(e, file=sys.stderr)
            return 2
        records = read()
        print(json.dumps(interest(checks, completed(records) + running(records, at), debt, args.days, at, judged), indent=2))
    elif args.command == "arm":
        at = now()
        session = hook_session(args.session) if args.session else own_session()
        if not session:
            print("no chat id: this shell names no chat, so pass --session (in VS Code, the last folder of the chat's debug-log path)", file=sys.stderr)
            return 2
        if not has_chat_log(session):
            print(f"no chat log for {session}: the Stop hook would never name it, so the guard would hold nothing; pass the chat's own id", file=sys.stderr)
            return 2
        planned = [item["id"] for item in json.loads(Path(args.plan).read_text())] if args.plan else None
        prune(at)
        path = session_file(session)
        save_run(path, {"run": args.run, "until": until_time(args.until, at).isoformat(), "session": session, "planned": planned, "armedAt": at.isoformat()})
        legacy = next((r for p, r in armed()[0] if p == run_path()), None)
        if isinstance(legacy, dict) and legacy.get("session") == session:
            run_path().unlink()
        print(json.dumps(json.loads(path.read_text())))
    elif args.command == "block":
        session = acting_session(args.session)
        choice, runs = pick(session)
        if not choice:
            print(unpicked(runs if not session else []), file=sys.stderr)
            return 1 if session or not runs else 2
        path, run = choice
        save_run(path, {**run, "blocked": args.reason, "blockedAt": now().isoformat()})
    elif args.command == "disarm":
        session = acting_session(args.session)
        choice, runs = pick(session)
        if choice:
            choice[0].unlink(missing_ok=True)
        elif runs and not session:
            print(unpicked(runs), file=sys.stderr)
            return 2
    elif args.command == "guard":
        try:
            payload = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            payload = {}
        output = guard(payload if isinstance(payload, dict) else {})
        if output:
            print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
