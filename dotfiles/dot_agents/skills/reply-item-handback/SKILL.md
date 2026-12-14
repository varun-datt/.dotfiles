---
name: reply-item-handback
description: The shape of the reply that hands a finished or blocked backlog item back to the owner. Use when an item session ends: merged, set To try, or stopped at a blocker.
disable-model-invocation: true
---

# Hand back an item

Write the reply in this shape, in this order. The first paragraph is the answer, with no heading. Leave out any section with nothing in it. Put anything worth saying that fits no section under **Also**, after the other sections.

The answer: the item's outcome in one or two sentences, naming the item: merged (quote the merge tool's outcome word for word), set To try, or stopped, and why.

**Needs you** — only when something does: the try's numbered steps, each from a walk of the same path; a decision; a blocker. Each decision or blocker is asked through the chat's question tool before the turn ends; here it gets one line naming that question.

**What changed** — each product change on its own line, starting with its label in bold (In your <product>; Built, needs an upgrade; In main, nothing to install; On a branch, not merged; Scratch only; Recorded only), with a link to it.

**Checked** — what proved it works: the tests, the proof run where the owner will run it, the renders looked at.

**Not approved** — choices the owner could still change cheaply, grouped by feature, most consequential first, each with its source and its review reason.

**Also** — anything else worth knowing that fits no section above.

Then the closing lines the user instructions give every finished task, in their order: **Next:**, the hand-off prompt when a new session takes it, the list worth distilling, and what is still open (or the closing sentence).
