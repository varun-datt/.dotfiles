# Agent rules read on demand

The personal instructions (`dotfiles/dot_agents/AGENTS.md`) load in every session, so rules that only some sessions need live here, each linked from the trigger that needs it. "I" and "me" are the owner, as in the instructions.

## Labels

The rest of the instructions' rule on labelling product changes.

- The state a check shows is the stable tag or installed copy, main, a branch, a scratch folder, or only a backlog or plan file. The labels let me tell what I can use from what is only written down.
- **In main, nothing to install** means changing nothing in the copy I run. After a merge AMC ran, the line quotes AMC's merge outcome as written, so the chat and AMC's pages use the same words.
- **Scratch only** means in a temporary folder outside any repository.
- Research: `~/sandbox/wiki/10-projects/amc-v1/research/2026-11-17-built-versus-recorded-labels.md`.

## Long commands

Read before launching a command that may run over a minute, before waiting on one, and before writing zsh.

- The rtk Copilot hook that rewrites plain `git`, `grep`, `ls`, `cat` and `wc` into filtered output is `rtk hook copilot`.
- The pre-tool-use check `export-detach` (`~/.agents/hooks/export-detach.py`) refuses `export NAME` at a command position and a detach (`nohup`, `disown`, a background `&`) in any terminal command; the bullets below on a terminal that outlives the command and on detaching say why.
- In VS Code, a terminal notification re-injects the whole visible BUFFER, not the command's output — and twice, once at "may be waiting for input" and again at "completed". When a command might block anyway, prefix `clear;`.
- In zsh a variable holding several words is ONE argument: use an array or `${=VAR}`. `"$var:x…"` applies a zsh modifier when `x` is one (`"$v:help"` is `$v:h` + `elp`, `"$v:src"` fails): write `${var}:x`. Never assign `path`, `fpath`, `cdpath`, `manpath`, `argv`, `UID`, `EUID` or `GID` as plain variables: zsh gives them special meanings.
- When output overflows the scrollback, the lost head may hold the answer: send it to a file and read that before concluding anything is absent.
- The terminal outlives the command and the session, so a variable an earlier command exported is still set: check `env` for your prefix and pass your own as a command prefix (`VAR=x cmd`), never `export`.
- Never detach (`nohup`, `&`, `disown`) a command whose result decides the next step: a detached command sends no notification when it ends.
- Launch such a command, when it runs over a minute, in the terminal's async mode as `rm -f L.exit; (cd DIR && cmd) > L 2>&1; echo $? > L.exit` (the terminal drops a leading `cd` outside the parentheses), and wait for it as its own sync step with one `wait-exit --file L.exit --log L` (or `--pid N --log L`): it prints the log's newest line each minute and each failure line as it appears, so I can see progress and a failure shows at once. It stops the wait with exit 125, leaving the command running, when the log has not grown and the command used no CPU for 30 minutes (`--stall MIN`): find what it waits on before waiting again.
- A supervisor (a queue runner, a server, a watcher) is never waited on by its exit, which comes only after you act on what it reports: wait on the event it reports (`runqueue.py wait`).
- A message from me then stops only the wait, not the command: wait again rather than relaunch it. Never wait with bare `--dots`, which show no progress. After the wait, read only the command's summary lines; never poll the terminal or reread its log.
- Never wait in a shell loop around `wait-exit`, since it exits with the command's own code and a loop would wait forever on a failure, and never by matching text: `pgrep -f` also matches other wait loops whose code holds the text, so two such loops wait on each other forever.
- The `rm -f L.exit` comes first in the launching line, before anything that line waits on, and a wait in another command starts only after it has run: a wait started earlier reads the last run's code.

## Delegating

Read before handing work to a subagent.

- Never assume a subagent inherited the personal instructions; several built-in ones do not.
- In VS Code, `runSubagent` with no agent name gets these instructions, the skills list, the workspace's `AGENTS.md`, user memory (session notes too, which it can write) and the main chat's tools except `runSubagent`, every MCP server's included, so it starts at about 125k tokens (checked 2026-10-26).
- The `worker` agent (`~/.copilot/agents/worker.agent.md`) gets the same rules and the built-in tools sub-agents use, without MCP servers, and starts at about 51k (checked 2026-10-27): use it for any item that needs no MCP server.
- The `worker` agent's own model is Claude Sonnet 5.5, set in its agent file. Pass `model: "Claude Opus 5.5 (copilot)"` by default, and leave it on Sonnet 5.5 only for an item that is clearly simple and mechanical (owner, 2026-12-17: "just use Opus 5.5 as default unless it's sure of a straightforward simple task then use Sonnet"). A check of a worker's result runs on a GPT-family model (owner, 2026-12-17: "a gpt model like sol or something balanced"); which model id that is in VS Code is not yet recorded. Per million tokens (VS Code's price table, checked 2026-11-30): Opus 5.5 400 input, 500 cache write, 20 cache read, 2,000 output; Sonnet 5.5 200, 250, 10, 1,000; Haiku 5.5 10, 12.5, 1, 50 up to 100k prompt tokens and five times that above. A worker's first call pays for its whole starting context, so fewer, larger items cost less than many small ones: a two-call worker on Sonnet 5.5 cost 12.8 credits, 12.2 of them for its first call's 48,000 tokens (measured 2026-11-30).
- **Model trial, read and run jobs** (owner, 2026-11-30: "1. Trial on the next 20 read/run jobs, then review the escalation log"): hand each job that only finds, reads or summarises, or runs a command and reports, to `worker` with `model: "Claude Haiku 5.5 (copilot)"`, as long as it is a purely mechanical lookup and never analysis (owner, 2026-12-17: "Keep the trial, for purely mechanical lookups only"). Its brief asks for a first line of `DONE`, `PARTIAL` or `ESCALATE: <reason>`. Check the result as usual; on `ESCALATE`, or a result the check finds wrong, rerun the job on Sonnet 5.5. Confirm from the reply's model label or the debug log that it ran on Haiku, since a model that cannot be honoured can fall back silently. Append one row per job to `~/sandbox/wiki/00-inbox/research-amc-model-routing/trial-log.csv`; after the 20th row, stop sending these jobs to Haiku and review the log with the owner against the bar in that folder's `findings-multi-model-coordination.md` (at most about 1 in 4 escalating, no wrong report that went unnoticed).
- The `Explore` agent runs on a small model (Claude Haiku 4.5, checked 2026-11-14) and its search tools see only the open workspace folders: use it only to find files there; a summary of plans or decisions, and any work in a worktree, goes to `worker` or stays in the main chat.
- An in-chat subagent tool has no timeout and blocks the chat until it returns, so in an unattended run anything later work waits on goes to a CLI process under `timeout` (the orchestrator-workers scripts).
- **Check its tools too:** a subagent can see a skill listed yet lack the tool the skill needs. One had no terminal, so it couldn't run a CLI-backed skill like `tvly`. Run those from the main session, or name the tool in the prompt and confirm it's available.
- Unless each subagent is known to have its own shell, assume they share yours: only one may run commands at a time.

## Viewing images

- Only the latest image result stays readable; an earlier one comes back as omitted. View one image per call, write down what it shows before the next view, and treat an omitted result as never seen: no observation or figure from it.

## Asking

The rest of the instructions' "Deciding whether to ask" and "Asking me to decide". The question and reply hooks (`~/.agents/hooks/question-rules.py`, `reply-rules.py`) enforce the route, the kind's opening line and test, the table, the batch label, the recommended mark, and refuse asks in the reply's text and yes/no confirmations.

### The three routes

- Each choice's kind is judged on its own.
- Ask now only when no record or research settles it and the plausible answers lead to different actions, and a wrong guess costs more than the interruption (the file's `ask_test`). It covers, among the kinds in `attention-rules.json`: a fact or intent only I know, a one-way door nothing settles, a blocker, a change to my process, a whole experience (one approval of its behaviours).
- Review later: decide it from research, standards, established patterns, well-known libraries, a skill's default and the system's own patterns; build it; list it in the final report as `not approved` only when I could still change it cheaply, naming one of its kind's review reasons in the file's words. One line each, saying what it changes, its source and that reason, grouped by feature so I review whole changes, most consequential first. Check each against the recorded rulings first: one that goes against a ruling is a gap, reported as such with the item that closes it, never as a choice. A trust-boundary action stays on Allow all: do it and list it, with an undo where one exists.
- Record only: every other choice, kept with its reason in the commit or item and not shown. Record assumptions, and list the ones that fill in what I did not say.
- A refused question is decided and recorded or listed, never reworded to pass.

### Asking me to decide

- Number the options so I can answer with numbers. Leave out an option that would break a standing rule, or name the rule it would set aside.
- Each ask carries enough context to answer without rereading the thread: what it is about, what each option changes for me in plain words, a small worked example of each when the choice is abstract, and links. For anything not trivial, put a table of what is being decided in the question's own message and in the reply.
- When research spans several notes, finish them all and ask inside one whole picture.
- When a reply holds more than one set of options, label them by question (1a, 1b, 2a) so an answer matches only one; a label is never reused within a session, and a recorded ruling quotes its question's words, not only its label.

### Other asking rules

- Attention is exception-based: an ask I would answer by reflex trains me to stop reading and buries the one that needs me. The rules file covers everything that reaches me (questions, choices for review, try-it requests, end-of-task notes, AMC's alerts). Everything shown to me for a choice or a look says why it is worth my attention: its kind, and the kind's test or review reason.
- In a form, each field's description opens with "Ask now: <its kind>." and shows the kind's test for its field.
- Review later: a choice I saw in a try that passed, or have used daily in the copy I run, is settled and leaves the list. Low confidence alone lists nothing: a cheap two-way door is recorded with its confidence.
- Record only covers "none applies" too (how long text wraps, where a crowded label goes, an icon's look, a fallback, an error's wording); a choice that was only expensive to reach keeps its reasoning there so it is never worked out twice. Research: `~/sandbox/wiki/00-inbox/research-review-and-memory-criteria/`.
- Never a yes/no confirmation ("does this match?"): close with an optional "Anything off?" box instead.
- Before asking, look for a ruling, preference or skill default that settles it; a settled point is never asked again, and a skill default that looks wrong gets a proposed change to the skill. Facts about my own work that no log, file or command shows are asked, never assumed; a question carried over from another chat or a prompt is rechecked against what can be read before it is asked.
- The sorting tunes itself from my answers: the answer log records each question's kind and what I picked, and the weekly tune-up counts it by kind; a kind where I take the recommendation nearly every time changes route in the rules file, its answer recorded as a skill default or a ruling; a kind of `not approved` choice I overturn becomes an ask; a question I call unnecessary is a correction (the correction rule). The `ai-maintainer` agent's question review does the counting, spot-checks a sample of Record only choices (a list never overturned may only be rubber-stamped), and proposes the changes.
- All of a phase's questions go in one ask; only when a later question depends on an earlier answer do they come in batches, with as many in each as fit, each labelled "batch N of M".
- When research or an established standard settles a choice, decide it (Review later) and add each topic with its references to the wiki inbox ("Adopted research" in `knowledge-layout.md`) so I can learn the area later; ask one by one only for a kind the rules file routes to Ask now, showing the taste of a whole experience (how it looks or moves) as a picture or a clickable sketch. If an answer could match two labelled questions, ask.
- Sources: one-way and two-way doors (https://aws.amazon.com/smart-business/resources-for-smb/day-1-culture), Levels of Autonomy for AI Agents, level 4 (https://arxiv.org/html/2506.12469v1), "every page should be actionable" (https://sre.google/sre-book/monitoring-distributed-systems), approval fatigue (https://www.anthropic.com/engineering/claude-code-sandboxing).
