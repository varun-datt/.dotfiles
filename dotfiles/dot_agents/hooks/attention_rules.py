"""The attention rules file (attention-rules.json), read by the question, answer-log and reply checks."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(os.path.dirname(HERE), "attention-rules.json")
SHOWN = "~/.agents/attention-rules.json"


def norm(text):
    return " ".join(re.findall(r"[a-z0-9']+", (text or "").lower()))


def load():
    with open(os.environ.get("ATTENTION_RULES", PATH)) as f:
        rules = json.load(f)
    rules["by_name"] = {norm(k["name"]): k for k in rules["kinds"]}
    rules["by_name"][norm(rules["none_applies"]["name"])] = {"id": "none", **rules["none_applies"]}
    rules["confirm"] = [re.compile(p, re.I) for p in rules["confirmations"]]
    return rules


def review_reasons(rules):
    return [r for k in rules["kinds"] if k["route"] == "list" for r in k.get("review_reasons", [])]
