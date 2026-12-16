---
name: distill
description: Distills a source into lasting records, with a mode per source - a finished or paused agent session (the default, read from its full log on disk rather than the context window), a research, spike or scratch folder, or a document. Workspace knowledge goes into the knowledge base tied to the repository's folder, keeping in the repository only what its code needs, else into the repository's own homes (or a standard layout it creates), personal and generic knowledge goes to the user's wiki inbox, each item verified first; then it reports what it kept and dropped. Use when the user asks to distill, wrap up, archive or hand off a session, to save what a session learned, or to distil, mine or clean up a research folder or a document. Closing out and archiving a project, area or learning note is archive-closeout, which calls this skill. Replaces distill-session.
---

# Distill

Turn what a source holds into records someone will use later, then report. Most sources yield a few lines; some yield none. Where the workspace's own instructions differ from these steps, follow the workspace.

## Mode

Pick the mode from what the user named; with no argument, distill this session.

| Mode | Source | Read also |
| --- | --- | --- |
| session | this session's full log on disk, not the context window; the files it changed and its commits | [references/session.md](references/session.md) |
| research | a research, spike, probe or scratch folder | [references/research.md](references/research.md) |
| document | one document: a design, a plan, a long note, a report | [references/document.md](references/document.md) |

The steps below hold for every mode; a mode's reference adds to steps 2 and 6.

## Models

Route each kind of work to the cheapest model that does it as well; credits are billed by token, and a long source is mostly input.

| Work | Model | Why |
| --- | --- | --- |
| Reading a chunk and listing candidates | GPT-6.1 Sol | Extraction, not judgement. On 2026-10-30 Sol read a chunk for 23.5 credits that Opus read for 61 on average, and listed the most candidates; the default model refused a chunk on 2026-10-27 and Opus one on 2026-10-30, and Sol read both |
| A chunk its reader refused | The other family (Claude Opus 5.5) | On 2026-10-27 halving a refused chunk did not help and switching family did |
| Checking quotes and coverage | `session_log.py`, no model | Mechanical |
| Judging, writing records, the report (step 3 on) | Claude Opus 5.5 | Judgement against existing records: a miss loses a record, a wrong call adds a duplicate |
| A session, however short | Fresh subagents only; the chat coordinates | The chat's own context is the session's, long or already compacted |
| A research folder of up to two chunks, or one document | This chat, no subagent | A subagent's start (about 50k tokens of instructions) costs more than it saves |

In VS Code, start chunk readers as the `distill-reader` agent and the judge and the writer as the `worker` agent, so none carries the MCP servers' tools a default subagent starts with. Pass the model to the subagent call as `GPT-6.1 Sol (copilot)`; there is no effort setting per call, so each model runs at the effort VS Code is set to for it (on 2026-10-30, Opus high and Sol medium). In Copilot CLI, pass `--model`. Claude Haiku 5.5 and GPT-6 Luna cost about a fortieth of Opus per token (VS Code's `models.json`, 2026-10-30) but are untested here: try one beside Sol on two chunks before routing reading to it.

Copy this checklist into your reply and tick it as you go:

```text
- [ ] 1 homes found   - [ ] 2 every part read   - [ ] 3 each judged and sorted
- [ ] 4 verified and written   - [ ] 5 personal items captured   - [ ] 6 finished   - [ ] 7 reported
```

## 1. Find the homes

Take the first that applies, per kind of record:

1. **The tied knowledge base.** Run `python3 ~/.agents/skills/distill/scripts/knowledge_home.py tie`. When it names a knowledge base, a workspace item stays in this repository only if every reader of the repository may see it and something the repository runs reads or cites it, a code change here could make it false, or anyone working here would act wrongly without it. Everything else, research, gotchas and lessons included, goes to that knowledge base, in the project or area for this repository, by its `AGENTS.md`; this wins over the repository's declared homes. A hook refuses a new research, notes or dated file, a new gotchas file, and a gotchas line that names no file in the repository, at an agent's write and at commit.
2. **This repository's declared homes.** Read `AGENTS.md` (its `Layout:` line first; also `CLAUDE.md`, `.github/copilot-instructions.md`) and the README for where decisions, the plan or backlog, gotchas, reference and handoff notes go. Use them even when they differ from the standard layout; never open a second home for the same kind.
3. **The parent knowledge repository.** If this repository sits inside another git working tree (`git -C .. rev-parse --show-toplevel`) whose `AGENTS.md` says `Layout: knowledge (PARA)` or whose root has `10-projects/` and `20-areas/`, write workspace items there, in the area or project for this repository.
4. **The standard layout.** For a standalone repository, create only the folders this run needs, as described in [references/layout.md](references/layout.md), and link each from `AGENTS.md`.

## 2. Gather candidates from all of it

1. Read all of the source, not only what is in view. For a session that is its full log on disk: after a compaction the context window holds only a summary. [references/session.md](references/session.md) condenses the log into chunks and checks that every chunk was read.
2. Ask the review questions of each part: what did we expect, what happened, why (ask twice), what will we do next time. Include what went well.
3. Write down every candidate: corrections the user made, mistakes made twice, facts the code does not show (decisions and their reasons, where outside information lives, tool traps), open work with what releases it, and what worked. Gather generously; step 3 judges. When subagents read the source, write once, in the prompt, a short list of what is already recorded (one line per topic with its record's path: the repository's AGENTS.md rules, the personal instructions, the trap tables of the skills the source touched) and ask for only what those lines do not already say; a reader opens no file but its chunk, because the judge checks the records once for all chunks. Say which topics the source has already moved elsewhere (such as findings already in a skill) so readers skip them.
4. Check the source's own claims and outputs for errors; report only the major ones.

## 3. Judge, then sort each candidate

Merge candidates that say the same thing. Keep one only if it passes every test below; otherwise drop it with the reason of the first test it fails.

| Test | Drop reason |
| --- | --- |
| Nothing already says it: not the code, git history, instructions or an existing record (search them; fix a record this source proved wrong instead of adding one) | `recorded` |
| Without it, a future session or the user would act wrongly or lose time; what happened, told as a story, does not count | `story` |
| It holds beyond this source, or it is open work with what releases it | `one-off` |
| The source showed it, rather than guessed it, and did not later show it wrong | `unsupported` |
| A lesson states the expectation that failed, not only the fix | `fix-only` |

Expect few: most sources leave a handful of records. When more than about ten pass, apply the tests again, harder, and merge before writing; a long list is the bloat this step exists to stop.

Then weigh the home: a record's cost is paid each time its home loads. An always-loaded home (the user instructions, `AGENTS.md`, a skill's description) takes it only when most sessions there need it, an agent was seen getting it wrong without it, and no check or hook could enforce it; otherwise it goes to the narrowest home read on demand (a skill body, the gotchas file, the item or commit). A fix in code or a check beats any record: propose the fix as an item instead of writing a gotcha. In order: a check or hook if it can be tested, a skill if it is a procedure, the repository's `AGENTS.md` if it is one repository's, the user instructions only if it changes all work; propose it at the widest level it holds (this case, this project, every project), user level included. Seen once and not costly, park it, dated, in a home read on demand (the item or commit, the gotchas file, the wiki inbox); promote it at the second occurrence or the first costly one, and make repeated work a skill or script at the third; a record unused for two ai-maintainer reviews moves down a level (an always-loaded rule to a skill body or the gotchas file, a listed skill to manual-only), unless it guards a severe, rare failure (data loss, a leak, a destructive command). For a research finding, name its category (a type of thing such as alert fatigue or progressive disclosure, not the one case), check whether a skill, the wiki or the user instructions already hold it, and propose its home in the research's report.

Give each kept candidate a **kind**: `fact`, `rule` (always or never), `procedure` (multi-step how-to), `event` (a decision, incident or outside change, with its date; not a merge, deploy or ticket update, which their own history holds; an incident that meets a postmortem trigger in [references/layout.md](references/layout.md) is offered the postmortem template), or `lesson` (expected, got, why, next time).

Give it a **destination**:

| Who reads it next | True only in this repository | True everywhere |
| --- | --- | --- |
| An agent | workspace: `AGENTS.md`, skills, instructions | personal agent layer: propose only (step 6) |
| The user | workspace: reference, timeline, state file (open work only, step 6) | wiki inbox (step 5) |

True for this repository but unsafe to commit there (private, employer or personal content in a shared or public repository): treat as personal. Fits two homes: store it once in the narrower one and link from the other. Team or organisation rules: flag, never write.

## 4. Verify and write workspace items

1. Write each entry as one concrete, checkable line, conclusion first, with its reason and a citation (path and line, commit, command or URL).
2. Before writing, re-open the cited source live (re-run, re-read, re-fetch) and note the commit or time. If it disagrees, write the corrected version.
3. Search the target for the same concept: update the existing entry rather than adding a near-duplicate, and fix or remove any entry this session proved wrong. Also remove what the home no longer needs: a gotcha or rule that a check or the code now enforces, a rule for one kind of task (move it to that skill).
4. Facts and events may be written directly. A new or changed `rule`, `procedure` or skill is shown as a diff and waits for the user's yes.
5. Keep an always-loaded file under about 200 lines; move detail into a linked file.
6. After editing a table or heading, re-read it: same cell count in every row, headings intact, nothing duplicated by a partial match.

## 5. Capture personal and generic items

1. Write the candidate lines to a scratch file, run `python3 ~/.agents/skills/commit-guard/scripts/guard.py --files <paths>` on it (redaction lists and secret scan), then delete the file; capture happens only on exit 0. On any other exit the flagged lines, or every line when the scan could not run, are dropped and reported, never captured.
2. Append each line with the wiki's own command: `make -C ~/sandbox/wiki capture M="<line>"`. One line per item: `[distill <mode> <date and time>] <kind>: <claim> (why: <reason>; source: <repository alias>, <path, commit or URL>) #distilled`.
3. Write the raw line before any rewording, and report the path the command prints. Do not file into wiki notes; its triage files the inbox later. Commit the capture file with `python3 ~/.agents/skills/distill/scripts/wiki_commit.py <path> -m "docs(inbox): <what>"`, which runs the wiki's validator on it and commits only it.
4. If the wiki is missing, append the same lines to `~/.agents/state/<workspace>/distilled-personal.md` and say so.
5. The wiki holds a summary of every project, area and system (`~/.local/share/chezmoi/docs/knowledge-layout.md`, "The wiki is the front door"). When the source changed what one says, or found a project, area or system with none, capture one line of kind `summary`: `summary: [[<note>]] <what changed or what it is>`; for a project, area or system with no note yet, write its proposed name without `[[ ]]`, because a link to a missing note fails the wiki's check. Work only in general terms.

## 6. Finish

1. Remove temporary files this run made; ask if you are unsure whether something is temporary. A research folder or document is removed only as its mode's reference says.
2. Drain the state file, `~/.agents/state/<workspace>/state.md` ([template](../../state/TEMPLATE.md)), which holds only what waits on the user, what is in flight, and what was settled for work in flight: update the topics this source touched in place (status, next step, a `- [ ]` line for what waits on the user), keep it under 25 KB with no dated log, move anything there that lasts to its home from step 3, and delete finished topics. Write it only with `python3 ~/.agents/skills/distill/scripts/state.py write`, which refuses when the file changed since it was read, or, for one change, `state.py replace FILE --old TEXT --new TEXT` (`--line` swaps the whole line starting with TEXT), which reads, checks and writes in one command, then run `state.py check` on it and report its warnings. When that path is a symlink to a repository's tracked `.agents/state.md`, commit only that file: `git commit --only .agents/state.md`.
3. Commit every workspace file you changed, with a message that says what was recorded. Never push.
4. Personal agent rules (true for this user in every repository) are not written: list them in the report as proposed text for the user's personal instructions.
5. You are done when every candidate has a home or an explicit "not worth keeping", and every repository you touched is clean.

## 7. Report

1. What the source was, what it did or found, and what it means.
2. What you recorded and where (count per destination), what you dropped (count per drop reason, with an example of each), and any major errors you found.
3. Proposed personal agent rules, verbatim.
4. Learnings for the user, not for yourself.
5. Any way to improve these instructions, or "none".

## Handoff

Session mode only. A handoff is not a yes to distill: list only the candidates that pass step 3 and its home test, with a count of those dropped, and distill only on the user's explicit yes. Then end with a short prompt that starts the next session: the goal, the user's decisions in their own words (apart from defaults and the agent's own picks, which are marked `not approved`), where the records are, the first step, and anything waiting on the user. Put it last, in a fenced `text` block under the heading "Next session". Do not save it as a file.

## Corrections

The rest of the personal instructions' rule for a correction, a repeated mistake, a fix that could recur, or a research finding that holds beyond its task. It applies in any session, whether or not this skill runs.

- The facts stated with evidence instead of asked are anything a log, record or the code shows: an agent's actions, an earlier chat's or a worker's included, or how a system behaves. State them even when a prompt asks to agree on them first.
- Find what let it happen from the logs and state it with its evidence, asking only when the cause lies in what the user said, meant or saw; name the first thing that went wrong, not only how to fix this case.
- Propose a pattern's home at the widest level it holds, by step 3's home bar: a fix in code or a check beats any record, and an always-loaded home takes a rule only when most sessions there need it, an agent was seen getting it wrong without it, and no check or hook could enforce it.
- A list of what is worth distilling shows only what passes that bar, with a count of what was dropped, whether or not this skill runs.
- Extend or replace a rule before adding one; ask when unsure.
- Raise any such pattern seen in the process, the code, the discussions or sessions, or anything else. When the user is watching, stop and raise it then; in a run the user left, stop only when it is wasting credits or making work repeat right then, else put it first in the final report and go through each one with the user on return, before new work.
- When the user edits the wording, name the pattern behind each edit and apply it across the whole artifact and every copy of it before showing it again; a term renamed in one file is renamed in all.
