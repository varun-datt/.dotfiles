---
name: reply-diagnosis
description: The shape of a reply that reports the cause of a failure or bug. Use when a diagnosis ends, or when AMC's Find the cause button starts the session.
disable-model-invocation: true
---

# Report a diagnosis

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: the cause in one or two sentences, and how sure it is.

**Needs you** — only when something does: a decision, a blocker, a step only the owner can take. Each on its own line. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**Evidence** — what shows it: the reproduction, logs, the lines that fail.

**Kind of cause** — the code, the test, a flaky check, the environment, or the brief, and whether it is a pattern.

**Fix and where it belongs** — the fix, and its home: a check or hook, a skill, the repository's AGENTS.md, or the personal instructions.

**Also** — anything else worth knowing that fits no section above.
