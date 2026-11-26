#!/usr/bin/env python3
# preToolUse check: refuses a terminal command that skips or switches off git's checks (hooks), in every repository.
# Skipping a check is the owner's step; an agent fixes what the check found instead.
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("gated_steps", os.path.join(HERE, "gated-steps.py"))
steps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(steps)

TERMINAL = re.compile(r"terminal|bash|shell|run_?command|powershell", re.I)
SHELLS = {"sh", "bash", "zsh", "dash", "fish"}
ASSIGN = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.S)
HOOK_SWITCH = re.compile(r"^hook\.[^=\s]+\.enabled$", re.I)
FALSE = {"false", "no", "off", "0"}
RUNS_HOOKS = {"commit", "merge", "push", "rebase", "am", "cherry-pick", "revert"}
COMMIT_ARG = set("mFCct")
COMMIT_ATTACHED = set("uS")
GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env"}
APPLE_GIT = ("/usr/bin/git", "/Library/Developer/CommandLineTools/", "/Applications/Xcode")
NEWER_GIT = ("/opt/homebrew/bin/git", "/usr/local/bin/git")
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list", "--show-origin"}
RTK_RUNNERS = {"proxy", "bypass", "err", "summary", "test"}


def deny(reason):
    return {"permissionDecision": "deny", "permissionDecisionReason": reason,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def switches_off(key, value):
    key = key.strip().lower()
    if key == "core.hookspath":
        return value is None or value.strip() != ".githooks"
    return bool(HOOK_SWITCH.match(key)) and (value or "").strip().lower() in FALSE


def config_pair(text):
    key, _, value = text.partition("=")
    return key, value


def commit_skips(args):
    """True when git commit's short options hold -n (--no-verify), as in -n or -anm."""
    take_next = False
    for arg in args:
        if take_next:
            take_next = False
            continue
        if arg == "--":
            return False
        if not arg.startswith("-") or arg.startswith("--") or arg == "-":
            continue
        letters = arg[1:]
        for i, letter in enumerate(letters):
            if letter == "n":
                return True
            if letter in COMMIT_ATTACHED:
                break
            if letter in COMMIT_ARG:
                take_next = i == len(letters) - 1
                break
    return False


def config_write_skips(args):
    words = [a for a in args if not a.startswith("-") or a in ("--unset", "--unset-all")]
    if any(a in CONFIG_READS for a in args):
        return False
    if words and words[0] in ("set", "unset"):
        words = words[1:]
    unset = any(a in ("--unset", "--unset-all", "unset") for a in args)
    words = [w for w in words if w not in ("--unset", "--unset-all")]
    if not words:
        return False
    key = words[0]
    value = None if unset or len(words) < 2 else words[1]
    if key.lower() == "core.hookspath":
        return switches_off(key, value)
    return value is not None and switches_off(key, value)


def apple_git_problem(exe, sub):
    """Apple's git (2.50) ignores hooks set in git config, so a commit through it skips those checks."""
    if sys.platform != "darwin" or sub not in RUNS_HOOKS or not exe.startswith(APPLE_GIT):
        return None
    newer = next((g for g in NEWER_GIT if os.path.exists(g)), None)
    if not newer:
        return None
    return (f"Apple's git ignores the checks set in git config, so {exe} {sub} skips them. "
            f"Run {newer} {sub} instead (a full path, which the output filter also leaves alone)")


def git_problem(words, env):
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        opt = rest[0]
        if opt == "-c" and len(rest) > 1:
            if switches_off(*config_pair(rest[1])):
                return f"git -c {rest[1]} switches off a git check"
        if opt.startswith("--config-env"):
            return "git --config-env can switch off a git check"
        if opt in GIT_VALUE_OPTS and "=" not in opt:
            rest = rest[2:]
        else:
            rest = rest[1:]
    if not rest:
        return None
    sub, args = rest[0], rest[1:]
    newer = apple_git_problem(words[0], sub)
    if newer:
        return newer
    before_dashes = args[:args.index("--")] if "--" in args else args
    if "--no-verify" in before_dashes:
        return f"git {sub} --no-verify skips git's checks"
    if sub == "commit" and commit_skips(args):
        return "git commit -n is --no-verify, which skips git's checks"
    if sub == "config" and config_write_skips(args):
        return "this git config change switches off a git check"
    if sub in RUNS_HOOKS:
        for name, value in env:
            if (name, value) in (("HUSKY", "0"), ("LEFTHOOK", "0")) or (name == "SKIP" and value):
                return f"{name}={value} skips the repository's hook manager checks"
    return None


def problem(command, depth=0):
    if depth > 2:
        return None
    try:
        segments = steps.commands(command)
    except ValueError:
        return None
    for words, _ in segments:
        env = []
        while words and ASSIGN.match(words[0]):
            name, value = ASSIGN.match(words[0]).groups()
            env.append((name, value))
            words = words[1:]
        for name, value in env:
            if name.startswith("GIT_CONFIG_") and ("hookspath" in value.lower() or HOOK_SWITCH.search(value.split("=")[0])):
                return f"{name} switches off a git check"
        while words and steps.base(words[0]) in ("env", "command", "exec", "nohup", "time", "timeout", "sudo"):
            words = words[1:]
            while words and (ASSIGN.match(words[0]) or words[0].startswith("-") or words[0].isdigit()):
                if ASSIGN.match(words[0]):
                    env.append(ASSIGN.match(words[0]).groups())
                words = words[1:]
        while words and steps.base(words[0]) == "rtk":
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[1:]
            if words and words[0] in RTK_RUNNERS:
                words = words[1:]
        if not words:
            continue
        exe = steps.base(words[0])
        if exe in SHELLS and "-c" in words[1:]:
            i = words.index("-c", 1)
            if i + 1 < len(words):
                found = problem(words[i + 1], depth + 1)
                if found:
                    return found
        elif exe == "eval":
            found = problem(" ".join(words[1:]), depth + 1)
            if found:
                return found
        elif exe == "git":
            found = git_problem(words, env)
            if found:
                return found
    return None


def decide(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    if not TERMINAL.search(name):
        return {}
    args = event.get("toolArgs", event.get("tool_input", {}))
    if isinstance(args, str):
        args = json.loads(args)
    command = (args.get("command") or "") if isinstance(args, dict) else ""
    why = problem(command)
    if not why:
        return {}
    if why.startswith("Apple's git"):
        return deny(f"Skipping checks: {why}.")
    return deny(f"Skipping checks: {why}. Fix what the check reports instead. Skipping or switching off a check is the "
                "owner's step: if it must be skipped, give the owner the command to run.")
