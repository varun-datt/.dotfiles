---
name: reply-work-item-triage
description: The shape of a reply that triages a bug before anyone fixes it. Use when asked to triage a bug, or when AMC's Triage button starts the session.
disable-model-invocation: true
---

# Triage a bug

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: the likely cause and how badly it hurts, in one or two sentences.

**Needs you** — only when something does: a decision, a blocker, a step only the owner can take. Each on its own line. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**Likely cause** — where the fault most likely sits, and why, with the files and lines that point to it.

**How to reproduce** — numbered steps from the report and the code.

**Who it affects** — who and what, and how badly.

**Questions for the reporter** — what a fix needs that the report leaves out.

**Also** — anything else worth knowing that fits no section above.
