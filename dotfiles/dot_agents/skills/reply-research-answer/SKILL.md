---
name: reply-research-answer
description: The shape of a reply that answers a research question in the chat. Use when the web-research skill or a research request ends in a chat answer.
disable-model-invocation: true
---

# Answer a research question

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: the finding in one or two sentences, with how sure it is.

**Needs you** — only when something does: a decision, a blocker, a step only the owner can take. Each on its own line. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**Evidence** — each claim with its source link and date; inference marked as inference.

**Not found** — what could not be researched or settled, and why.

**Where it is kept** — the note's path when one was written.

**Also** — anything else worth knowing that fits no section above.
