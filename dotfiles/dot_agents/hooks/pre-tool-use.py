#!/usr/bin/env python3
# preToolUse hook: runs the plain-questions, question-rules, gated-steps, npx-no-install, knowledge-home and skip-checks checks
# in one process,
# recording each question check's run (check_runs.py) so a check that stops running is noticed.
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_runs  # noqa: E402


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HERE, f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NAMES = ("plain-questions", "question-rules", "gated-steps", "npx-no-install", "knowledge-home", "skip-checks")
CHECKS = [load(name) for name in NAMES]
QUESTION_CHECKS = ("plain-questions", "question-rules")


def tool(event):
    args = event.get("tool_input", event.get("toolArgs", {}))
    return event.get("tool_name") or event.get("toolName") or "", sorted(args) if isinstance(args, dict) else type(args).__name__


def decide(event):
    rewrite = {}
    name, shape = tool(event)
    asks = CHECKS[1].is_question(event)
    for check_name, check in zip(NAMES, CHECKS):
        try:
            out = check.decide(event)
        except Exception as error:  # noqa: BLE001 - recorded, then the call goes on to the other checks
            check_runs.record(check_name, "error", tool=name, shape=shape, error=str(error)[:200])
            out = {}
        denied = out.get("permissionDecision") == "deny"
        if asks and check_name in QUESTION_CHECKS:
            check_runs.record(check_name, "deny" if denied else "pass", tool=name, shape=shape)
        if denied:
            return out
        rewrite = rewrite or out
    return rewrite


def main():
    try:
        out = decide(json.load(sys.stdin))
    except Exception as error:  # noqa: BLE001
        check_runs.record("pre-tool-use", "error", error=str(error)[:200])
        out = {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
