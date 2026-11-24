"""A record of each run of a check, so a check that stops running is noticed (check-health.py reads it)."""
import json
import os
import time

LOG = os.path.expanduser("~/.local/state/agent-hooks/check-runs.jsonl")


def log_path():
    return os.environ.get("CHECK_RUNS", LOG)


def record(check, outcome, **fields):
    """outcome: pass, deny, block, logged, unfixed, error or unread."""
    row = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "check": check, "outcome": outcome, **fields}
    try:
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        with open(log_path(), "a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def rows(path=None):
    try:
        with open(path or log_path()) as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []
