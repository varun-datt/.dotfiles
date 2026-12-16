#!/usr/bin/env python3
# preToolUse check: refuses a terminal command that exports a variable or detaches (nohup, disown, a background &).
import json
import re
import sys

TERMINAL = re.compile(r"terminal|bash|shell|run_?command", re.I)
OPS = ("&&", "||", "|&", ";;", "&", "|", ";", "\n")
AMP_REDIRECT = re.compile(r"&>>?|\d*[<>]&(?:\d+|-)?")
HEREDOC = re.compile(r"(?<!<)<<-?\s*\\?(['\"]?)([A-Za-z_][\w.-]*)\1")
ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
NAME = re.compile(r"^([A-Za-z_]\w*)(?:=|$)")
DURATION = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")
WRAPPERS = {"env", "command", "builtin", "exec", "time", "timeout", "gtimeout", "sudo"}
SHELLS = {"sh", "bash", "zsh", "dash"}
LONG = '"Long commands" in ~/.local/share/chezmoi/docs/agent-rules.md'


def deny(reason):
    return {"permissionDecision": "deny", "permissionDecisionReason": reason,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def without_heredocs(text):
    lines, ends = [], []
    for line in text.split("\n"):
        if ends:
            if line.strip() == ends[0]:
                ends.pop(0)
            continue
        lines.append(line)
        ends = [m.group(2) for m in HEREDOC.finditer(line)]
    return "\n".join(lines)


def segments(text):
    """The commands as (words, operator after them); quoted text stays in its word, quotes kept."""
    text = AMP_REDIRECT.sub(" > ", without_heredocs(text))
    out, words, word, quote, i = [], [], "", None, 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(text):
                word, i = word + text[i:i + 2], i + 2
                continue
            word += c
            quote = None if c == quote else quote
            i += 1
            continue
        if c == "\\" and i + 1 < len(text):
            word, i = word + text[i:i + 2], i + 2
            continue
        if c in "'\"":
            quote, word, i = c, word + c, i + 1
            continue
        if c == "#" and not word:
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        op = next((o for o in OPS if text.startswith(o, i)), None)
        if op or c in " \t\r":
            if word:
                words.append(word)
                word = ""
            if op:
                out.append((words, op))
                words = []
                i += len(op)
            else:
                i += 1
            continue
        word += c
        i += 1
    if quote:
        raise ValueError("unclosed quote")
    if word:
        words.append(word)
    out.append((words, None))
    return out


def unquote(word):
    if len(word) > 1 and word[0] in "'\"" and word[-1] == word[0]:
        return word[1:-1]
    return word


def base(word):
    return word.rsplit("/", 1)[-1]


def problem(command, depth=0):
    if depth > 2:
        return None
    try:
        parts = segments(command)
    except ValueError:
        return None
    for words, op in parts:
        words = list(words)
        if words:
            words[0] = words[0].lstrip("({")
            if not words[0]:
                words = words[1:]
        if op == "&" and words:
            return "detach", "a background &"
        while words and ASSIGN.match(words[0]):
            words = words[1:]
        while words and base(words[0]) in WRAPPERS:
            words = words[1:]
            while words and (words[0].startswith("-") or ASSIGN.match(words[0]) or DURATION.match(words[0])):
                words = words[1:]
        if not words:
            continue
        exe = base(words[0])
        if exe in ("nohup", "disown"):
            return "detach", exe
        if exe == "export":
            names = [NAME.match(w).group(1) for w in words[1:] if NAME.match(w)]
            if names:
                return "export", names[0]
        if exe in SHELLS and "-c" in words[1:]:
            i = words.index("-c", 1)
            if i + 1 < len(words):
                found = problem(unquote(words[i + 1]), depth + 1)
                if found:
                    return found
        elif exe == "eval":
            found = problem(" ".join(unquote(w) for w in words[1:]), depth + 1)
            if found:
                return found
    return None


def decide(event):
    name = event.get("toolName") or event.get("tool_name") or ""
    if not TERMINAL.search(name) or "powershell" in name.lower() or sys.platform == "win32":
        return {}
    args = event.get("toolArgs", event.get("tool_input", {}))
    if isinstance(args, str):
        args = json.loads(args)
    command = (args.get("command") or "") if isinstance(args, dict) else ""
    found = problem(command)
    if not found:
        return {}
    kind, what = found
    if kind == "export":
        return deny(f"Exporting: export {what} keeps {what} set in this terminal for every later command, and the "
                    f"terminal outlives the session. Pass it as a command prefix instead ({what}=x cmd).")
    return deny(f"Detaching: {what} detaches the command, and a detached command sends no notification when it "
                f"ends, so its result goes unseen. Run it in the terminal tool's async mode instead; for a command "
                f"over a minute, read {LONG}.")
