---
name: reply-pr-review
description: The shape of a reply that reviews a pull request. Use when asked to review a pull request or change, or when AMC's Review button starts the session.
disable-model-invocation: true
---

# Review a pull request

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: the verdict (ready to merge, ready after the fixes below, or not ready) and the one reason that decides it.

**Needs you** — only when something does: a decision, a blocker, a step only the owner can take. Each on its own line. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**Findings** — by severity, high first; each with its file and line, what is wrong, why it matters, and a check or test that would show it.

**What was checked** — what was read and run, and what was not.

**Also** — anything else worth knowing that fits no section above.
