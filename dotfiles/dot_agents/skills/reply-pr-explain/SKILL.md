---
name: reply-pr-explain
description: The shape of a reply that explains a pull request. Use when asked to explain a pull request or change, or when AMC's Explain the change button starts the session.
disable-model-invocation: true
---

# Explain a pull request

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: what the pull request does and why, in one or two sentences.

**Needs you** — only when something does: a decision, a blocker, a step only the owner can take. Each on its own line. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**What it changes and why** — the changes grouped by purpose, not by file.

**How the parts fit** — one Mermaid diagram, in a fenced code block marked mermaid, when the change spans more than one part; else one sentence.

**Where to start reading** — the files in reading order, each with its path and why to read it there.

**Also** — anything else worth knowing that fits no section above.
