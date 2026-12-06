---
name: web-research
description: Answers a research question from primary web sources, as a cited answer in the chat or as one cited, dated note where the repository keeps research. Use when the user asks to research a topic online, search the web, look something up, find current information, compare options, or produce a research report; when research is handed to a worker or subagent (one worker per question); or when a decision waits on an outside fact and the answer should be a file.
---

# Web Research

The one entry for web research, with two outputs:

- **Chat answer** (the default): the answer goes in the chat reply. Write it in the shape of `~/.agents/skills/reply-research-answer/SKILL.md`.
- **Note**: one cited, dated note where the repository keeps research. Use it when the caller asks
  for a file, when a decision waits on the answer, or when you are a worker or subagent given one
  question.

If you are already a subagent or worker, do the research yourself: never start another agent, and
skip step 3.

## 1. Plan

1. Write down the question, the answer that would settle it, and the stopping point.
2. Search the owner's knowledge first: `python3 ~/.agents/skills/kb/scripts/kb.py search "<question>"`.
3. Break the question into distinct, non-overlapping subtopics, with 3 to 5 searches each unless
   the caller set another budget:
   - Simple fact-finding: 1–2
   - Comparison: one per option, max 3
   - Complex investigation: 3–5
4. Keep raw output in `research_<topic>/raw/` in a temporary folder outside the repository, unless
   the user or the active instructions name another location. With more than one subtopic, write
   `research_<topic>/research_plan.md` with the question, the subtopics, what each should return,
   and how the results will be combined.

## 2. Gather

- Before a caller starts several researchers at once, it runs
  `sh ~/.agents/skills/web-research/scripts/tvly-quota.sh` and tells the owner if fewer than about
  30 Tavily credits remain per researcher, because one shared quota ends every researcher's search
  together. When `tvly` refuses, the researcher stops and the caller tells the owner, who may add
  credit; `curl`, the fetch tool or OpenAlex's API are used only after the owner's yes, and `gh
  api` only for a repository's own files. The script has read zero both
  before searches were refused and after they worked: a refused call, not the script, shows the
  quota is gone.
- Primary sources first: official docs, source code, specs, changelogs, first-party APIs and the
  paper itself. Follow each claim back to the source that owns it; a secondary write-up is only a
  lead to one.

Run every search and extract yourself, one command at a time, and save each result under `research_<topic>/raw/`, named by subtopic:

```bash
tvly search "<query>" --json -o research_<topic>/raw/<subtopic>-search-<n>.json
tvly extract "<url>" --json -o research_<topic>/raw/<subtopic>-page-<n>.json
```

Subagents don't run these: in VS Code they share your shell, so two running commands at once can get each other's output.

## 3. Delegate (main chat only)

Spawn one subagent per subtopic with the agent's subagent or task tool, up to 3 in parallel, to read the saved files. Subagents don't see this conversation, so each prompt must stand alone:

```text
Read the files in <absolute path>/research_<topic>/raw/ whose names start with <subtopic>-.
Do not search, fetch, or run commands. Write key facts, short quotes, and the source URL for
each claim to <absolute path>/research_<topic>/findings_<subtopic>.md, list what the files
could not answer, then return a short summary.
```

- Give every path as an absolute path.
- If no subagent tool is available, read the files and write the findings yourself.

## 4. Second round

List what is still unanswered, and each claim that rests only on a secondary source. Whoever ran
step 2 (the main chat, never a subagent) runs one more round of searches and extracts aimed at
those gaps, within the budget, then stops.

## 5. Write

Both outputs:

1. Read every `findings_*.md` file, if step 3 ran.
2. Lead with the answer to the original question, integrating the subtopics.
3. Put a source on every claim (a URL, or a file and line), and mark each claim as evidence (read
   in that source) or inference. Name conflicting sources.
4. List what was not found: what stayed unresolved, and every source that could not be read or was
   read without `tvly`, with why.
5. Check the citations: for each claim, open its saved extract or the subagent's quote and confirm
   the source says it; drop or re-mark any claim it does not support. A quote supports only its
   own clause: quote the original, not a summary that widened it; read the clause and default
   that govern each sentence before joining two; and check the conclusion on its own, since every
   quote can be right while the conclusion misdescribes the behaviour.

Chat answer: the reply holds it; write `research_<topic>/research_report.md` only when the user
asks for a report file.

Note: one Markdown file named `YYYY-MM-DD-<topic>.md`, in the knowledge base tied to the folder
when `python3 ~/.agents/skills/distill/scripts/knowledge_home.py tie` names one (its research home,
by its `AGENTS.md`), else where the repository keeps research (the home its `AGENTS.md` names, else
its existing research folder, else `research/`); say which.
Return the note's path and a summary of three lines at most. The caller checks the note against
its question and the owner rules on it; there are no critique or fix rounds.

## Product picks

When the question is which product to buy, and it costs over about $50, is about safety or a
child, or is installed or tied to an app, run seven checks and name in the answer each one
skipped and why:

1. Every current option: start from the whole field for the need (review roundups, the category's
   main brands, launches in the last 12 months), not the models earlier research or the question
   named; confirm each finalist is still made.
2. Owner and community reviews (Reddit, owner forums, long-term reports), beside paid-review sites.
3. A cheaper alternative of similar quality, and what the extra money buys.
4. Price history and sale timing: the usual sale price, the low, and when the current sale ends.
5. Fit with the place and the other things it works with (size, load, power, hub or app).
6. Rebates (utility, maker, card).
7. Return terms from the seller's own page, with the window and who pays shipping.

## Practices

- Plan before delegating.
- Keep subtopics distinct so findings don't overlap.
- Stop at the budget; 3–5 searches per subtopic is usually enough.
- Rule out an option only against its strongest version. Shipping products give a prior, not a
  requirement; no complaints measures silence, not absence; and the call most likely to be
  motivated goes to a reviewer who does not see its defence.
- If `gh` cannot read a public repository, read its pages with `tvly extract`.
- A `tvly research` report is a list of leads, not evidence: quote only pages read through `tvly extract` or a search hit's passage, and say where the report was wrong. Of three reports on 2026-10-25, one found nothing on its question, one cited blogs over the primary sources, and one called METR an undefined metric.
- An extract that returns only page chrome (navigation, sign-in or cookie text) is a failed read: say so and read the page another way. An arXiv `/abs/` page extracts this way; the search hit for its `/html/` version carried the abstract.
