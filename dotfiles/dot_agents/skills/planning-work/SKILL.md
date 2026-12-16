---
name: planning-work
description: Decide which work comes first and how long it takes - rank work by value (gates first, then cost of delay divided by the scarce resource, with a card of measured and judged inputs), estimate it in minutes from measured pace, and plan, run and report a window of unattended work. Use when proposing, ranking or planning work in any repository (what to do next, a run's plan, a fix, a flaky test or a debt payment), when asked for an estimate or "how long will this take", when the owner approves a list of items to build, or when the owner leaves the agent to work alone for some hours. Also when recording, closing, archiving, labelling or reviewing a backlog item, an idea or a tech-debt row, in any kind of repository. Not for project schedules, story points or other people's work.
---

# planning-work

Every proposal or plan ranks its candidates by value first: gates, then cost of delay divided by
the scarce resource, each proposal carrying its card of inputs. Method:
[references/value.md](references/value.md). The rest of this skill turns the ranked list into
minutes and a plan.

A language model estimates in human time: its pre-task estimates "overshoot actual duration by
4–7×" (arXiv 2604.00010), and an agent's estimate "is often from training data, which is based on
human speed" (agent-estimate, Show HN). On 2026-10-25 this agent estimated 49 items at 1,245
minutes and spent 358; no estimate went below 10 minutes while 40 items took under 10. So never
judge minutes. Estimate from evidence, best first: the kind's logged history (the outside view);
else a count of rounds, the unit agent-speed estimators use; judged minutes only as a last resort,
corrected by this agent's judged history. Forecast by Monte Carlo. Evidence and method: the wiki
note `00-inbox/research-agent-work-planning/findings-estimation.md`.

`scripts/estimates.py` keeps the history in `~/.agents/state/estimates.jsonl` (or `$ESTIMATES_LOG`).

## Implementing

The personal instructions' "Implementing" rule keeps its core always loaded; the rest is here and holds for all implementing, attended or not.

- Iterate fast: stop for a question or a ruling, never only to show a change, and don't deliberate at length first. Deep work (research, analysis, design) is the exception: once its scope is confirmed, it runs and reasons as long as it needs.
- Plan each piece of work small enough that the model works on one thing, with its risks, edge cases and tests listed and a validation step at its end, so no major issue gets through.
- Record each issue found where it belongs: a major one gets an analysis of its kind of issue (what let it through, what stops it) as well as a fix; a minor one goes to the tech-debt list only when it is worth fixing later (the personal instructions' follow-up rule).
- No review per piece; at the end of large feature work, ask the owner whether to run a dedicated review session now or defer it.
- When the owner leaves the chat to work alone, or approves a list of items, this skill's run guard keeps the turn going until every item is done or one blocker stops them all.
- A chat is always working, asking (through the question tool), or waiting in-turn on a command or worker it started, never on a pipeline, build or someone's review: that step is recorded as waiting on it, the next item starts, and a quick poll between calls or at the start of a turn picks it up when it finishes. It ends a turn only when the work is done (closed as the personal instructions' task-done rule says) or one blocker stops every remaining item.
- A turn that starts without the plan in view, after a compaction or a terminal notification, reads its topic in the state file before acting.
- A compaction summary's claims are hearsay: check each against the log or the files before acting on it or reporting it.

## Backlog

Work to do has one home per repository, holds only items worth the time and credits, and is
reviewed weekly. Recording, closing, labelling, placing in a milestone and reviewing items, and where the backlog lives
for each kind of repository: [references/backlog.md](references/backlog.md).

## Before

1. Run `date`. Write down the window's end and the stop time: the end minus 30 minutes for the
   wrap-up.
2. Rank the candidates by [value](references/value.md), gates first; enablers go before the
   feature they serve and count toward it. A flaky test or debt row takes its cost of delay from
   `estimates.py interest --checks <check log> --debt <register>`. No kind of work gets a share: the mix is reported after
   the run, not asked or planned ([references/work-mix.md](references/work-mix.md)). Then ask the
   owner, in one question round before they leave:
   - the pick from queue A, and any ruling the value method leaves to the owner;
   - every decision the planned items need. A UX decision not taken is built as the recommended
     option, chosen from human-factors research (the `visual-house-style` skill's attention and
     interaction rules), and flagged for review.
   - one budget for paid live runs (a real engine that spends the owner's credits): estimate each
     item's paid calls (messages, side questions, summaries, workers it starts) and the runs they
     group into, and ask once. Runs inside the approved budget need no further ask; ask again only
     to go over it.
3. Split the work into items that each end in a commit or a finished artifact, not in a question.
   One feature at a time, its tests and doc updates inside it. A proposal or plan the owner rules
   on gives each scope word a number or a list ("one to three real tests per path", not
   "critical paths stay real"), so the ruling cannot mean two things.
4. Give each item a kind from [references/pace.md](references/pace.md) and an estimate with its
   method, best first:
   - `history`: `estimates.py estimate --kind fix` gives the P50 and P90 once the kind has 5
     logged items.
   - `rounds`: count the think, write, run and verify cycles the item needs with agent-estimation's
     anchors (1–2 boilerplate, 3–5 moderate, 5–10 exploratory, 8–15 high uncertainty), add 10–20%
     for joining parts, and run `estimates.py estimate --rounds <n> --risk <1.0 to 2.0>` (3 minutes
     a round until the log corrects it).
   - `judged`: a minute figure, only when neither works, flagged as a guess.

   The order is a rule, not a menu: an agent left to choose takes a lower-ranked method. On
   2026-11-05 four in-chat items were estimated by rounds while `fix` and `feature` had 69 and 121
   logged items: 117 minutes estimated, 19.1 actual; their history P50s give 25.5. Known defect:
   `start` accepts `--method rounds` for a kind with 5 or more logged items; it should refuse it.

   An item a person would need hours for is where agents fail more often (METR: the 80% time
   horizon is about a fifth of the 50% one), so split it until each piece ends in a commit.

   A feature built with the owner's yes to its behaviours, the repository's full check, renders
   and a merge per item is kind `feature-gated`, not `feature`, whose history holds none of those
   steps. An item that first adopts a library, draws a new kind of picture or first reads a real
   outside system's output (a real test run, a real service's data) is estimated by rounds with
   `--risk 2.0`.
5. Forecast: write the plan as JSON (`[{"id", "what", "kind", "estimate", "method"}]`, where
   `what` is one line saying what the item is: after a compaction, ids alone lost what four items
   meant, 2026-10-26) and run
   `estimates.py forecast --plan plan.json --window <minutes to the stop time>`. It draws `history`
   items from their kind's logged actuals and corrects the others by their own method's history.
   When workers run in parallel (the queue runner's `--slots N`), add `--slots N`: `worker-*` kinds
   share N slots, an item with `"slot": false` runs beside them (a review or research), any other
   kind runs one at a time in the chat's own lane, and `"after": ["<id>", ...]` holds an item until
   those earlier items finish; a waiting item holds no slot. The output adds `slots` and
   `sequential_p50` (the one-at-a-time sum). `--slots 1` reproduces the old numbers only for plans
   without `slot` or `after` fields: with `slot: false` an item runs beside the single slot.
   Fill the plan to the window's P50 in rank order, then add an overflow tier from the backlog, in
   rank order, up to what fits at P90. Say what is out of scope.
   For work that spans days ("when will these 12 items be done?"), also run
   `estimates.py throughput --items <N> [--kind <kind> ...] [--days 28]`: it draws past days'
   finished-item counts, days with none included, and prints the days to finish at P50, P85 and
   P95, since a forecast that skips zero days runs early. Give both forecasts when
   they differ. Imported worker rounds count only when their kind is named.
6. Arm the run guard: `estimates.py arm --run <run> --until <stop time HH:MM> --plan plan.json`.
   While it is armed, a Stop hook (`~/.copilot/hooks/run-guard.json`) refuses to let that chat's
   turn end before the stop time while a planned item has no `end`. The script finds the chat
   from the shell (the Copilot CLI's chat id, which AMC's Copilot chats also carry) and maps an
   AMC chat id to its Copilot session, the id the hook names; it refuses an empty id or one with
   no chat log. Pass `--session` only in VS Code, where the shell names no chat: the last folder
   of the chat's debug-log path. Other agent sessions (SDK and CLI runs) load the same hook, so
   the guard holds only that chat. Arming deletes runs whose stop time has passed. Each chat's run is its own file,
   `~/.agents/state/active-runs/<chat id>.json`, so two chats can each run a guard at once; an
   older single `active-run.json` is still honoured until it is disarmed. Each check is logged to
   `~/.agents/state/run-guard.log`. Write the plan, the stop time and the
   owner's decisions into the session memory too: a compaction or a terminal notification can
   start a turn with all of it out of view (2026-10-26).

## During

- Update the session memory's plan at each change of state (a commit, a check started or
  finished, a merge), so a compaction or the owner's question finds it current.
- A question from the owner during the run is answered first, in the next text the owner sees,
  before any further step of the item or the plan; the item resumes after the answer. The guard
  keeps the turn going between items; it never lets an owner's question wait for an item's end.
- Stamp every item: `estimates.py start --id <id> --kind <kind> --estimate <min> --method <method>
  --run <run> --size <S|M|L>` before it (an enabler adds `--serves <feature id>`), `estimates.py end --id <id>`
  after its commit. Start the clock before the item's first step, its reading included, not when
  its build begins. Never work out minutes by hand. An item another item covered, or one logged by
  mistake, is closed with `estimates.py drop --id <id> --reason "covered by <id>"` instead of
  `end`, so no history or report counts it (2026-10-26: two covered items logged 0 minutes).
  An item that waits for the owner's yes to its behaviours starts at its first reading as well,
  since its clock pauses while the question waits, and every item
  ends at its commit, before merges and records, so neither a wait nor the wrap-up is counted.
  `start` refuses a chat item while another chat item in the same run is open; worker items
  run beside them.
- Worker items (`copilot -p` runs of the orchestrator-workers skill) have their own kinds:
  `worker-build`, `worker-fix`, `worker-review`, `worker-research`. Workers took 7 to 66 minutes
  per build on 2026-10-28 (median 31, 14 builds) and reviews 2 to 48 (median 6, 11 reviews), against
  4 to 8 minutes for the in-chat items behind `fix` and `feature`, so never mix them. Import a run
  folder's history with `estimates.py import-run <run folder>` (it runs the sibling skill's
  `mine.py --json`, skips items already logged), then `estimates.py estimate --kind worker-build`.
  Merge and resume rounds are not imported. The imported actual is `active_min`: the sum of the
  gaps between a round's consecutive events, leaving out any gap over 10 minutes (`IDLE_GAP` in
  `mine.py`), so a round resumed hours later does not count the wait; `wall_min` is kept as its own
  field. For an id with an imported row, history uses that row only; the hand-logged row's estimate
  is kept, so `report` compares it with the imported `active_min`. Give each worker item in the plan
  the id its launcher logs as the round name (`<item>`, `<item>-fixN`, `<item>-review`).
- Per-item credits for workers come from the worker's own log (`mine.py`), not the account
  counter: the counter's delta double counts when workers overlap and includes the owner's other
  chats. Imported items carry `credits_source: "log"`. An in-chat item (its chat found as `arm`
  finds it, or under an armed run) takes its credits from that chat's own VS Code debug log or
  Copilot CLI events log for its start-to-end window and shows `"chat log"`; without a chat or a log it shows
  `"account counter"`. The counter stays as the whole account's total and the fallback.
- An in-chat item's clock pauses while a question waits on the owner: with a session, `end` reads
  the chat's question-tool calls (`QUESTION_TOOLS`) from its VS Code debug log or its Copilot CLI
  events log (an AMC chat id is looked up in AMC's database) and leaves their time inside the
  item's window out of `actual`; `wall_min`, `paused_min` and `questions` keep the start-to-end
  time, the time waited and how many questions waited. `repause` logs the waits an older item's
  `end` missed.
- Pass the item's size label to `start` (`--size S|M|L`). `start` records the chat's model and
  effort from its log, and without `--credits` estimates credits from past items run on the same
  model, effort and size (3 or more), else the same model and effort (5 or more), printing the
  median and the 1-in-4 high; a judged `--credits <n>` only where no history matches. Model and
  effort change an item's cost about fivefold, so a judged figure that ignores them misleads. A
  `how` record adds model, effort and size to an item logged before they were recorded.
- `start` and `end` each read the account's
  credits-used figure (`gh api /copilot_internal/user`, undocumented) and `end` stores the
  difference as the item's credit actual (in-chat items only). A failed read never blocks a stamp; it marks the
  item's credits unknown, with a reason code (`gh-missing`, `gh-exit-<n>`, `timeout`,
  `gh-error`, `bad-json`, `no-quota`, `no-figure`). On 2026-10-28, 21 reads 15 s apart from 11:16:50 to
  11:22:06, while this session made paid calls, read 858929 first and 858929 last: it did
  not move in those five minutes. That shows nothing about how often it moves; the lag after a
  known spend is not yet measured. On 2026-11-05 it rose 6 over a 20-minute in-chat run, then
  1,578 in the next 25 minutes: it lags or batches, so an item's delta reads near zero. It also
  counts every lane running at once, which is why an in-chat item takes its chat's own log first.
- Re-run the forecast after each item, and move the overflow line if it shifts.
- Count each live run's paid calls against the approved budget, and ask before a run that would
  go over it.
- Before a command expected to run over 5 minutes (a whole-suite run, a mutation run, a long
  build), write its expected minutes, from a measured or documented run, and a time limit into
  the plan, and wait on it with `wait-exit --log L --budget <limit>`. When the wait stops over
  budget (exit 123), stop the command and change the method (fewer files or tests, a narrower
  range) or ask; never wait again on the same command unchanged.
- Never hold a turn waiting on a pipeline, a build or someone's review: record the item as waiting
  on it, take the next item, and check it with one quick poll between other calls or at the start
  of a turn.
- When a feature turns out to need an enabler (a fix, a spike, some debt), take the enabler next and
  re-forecast.
- Carry each item to completion or to a blocker. An item is Done only when its stated targets
  are met or the owner accepts less after seeing the gap; a follow-up for the rest carries the
  owner's words and no condition the owner did not give. Where a case is unclear, let
  research decide it, say so in the commit and the plan, and keep it for the owner's review.
- When an item blocks on a decision, write the question down and take the next item. A question
  that blocks nothing never ends a turn: it goes in the session memory for the final report. Only
  when something blocks every remaining item, `estimates.py block --reason "<what,
  why>"` lets the turn end; the next `start --run <run>` re-arms the guard.
- A turn that starts without the plan in view reads the session memory before anything else: on
  2026-10-26 a turn begun by a terminal notification lost the plan and ended on a question about
  an unrelated failing test, mid-run.
- Unattended runs send each item to a `copilot -p` worker under `timeout`, through the
  orchestrator-workers skill and its queue runner, even items small enough for the chat: an
  in-chat sub-agent call has no timeout, and one stalled a run for 3 h 11 min (2026-10-27); the
  chat's own model request can hang too, with no first token and no turn end for the Stop hook to
  see, and one held a run for 4 h 47 min (2026-10-30, owner's ruling the same day). Keep in-chat
  sub-agents (`runSubagent`, agent `worker`) for short attended work. Brief a worker with the
  item's `what`, the owner's rulings and the files; read its diff and look at its renders before
  the next item. A repository whose `AGENTS.md` says items are built in the main chat wins over
  this: the chat builds them and a hung request is an accepted risk.
- Keep the todo list current: after a reset it is the one list still in view, and a stale one makes
  a run look unstarted.
- Polish found on the way becomes a backlog item, not work now.
- When the plan is done, spare time buys depth: more test cases, and at most two second-model review
  rounds per run, fixing high severity only; lower findings go to the backlog.
- Stop only at the stop time, or when every tier is empty.

## After

- `estimates.py disarm` first, so the wrap-up's final message can end the turn.
- The final message follows the `reply-run-report` template (`~/.agents/skills/reply-run-report/SKILL.md`).
- `estimates.py report --run <run>`: estimate against actual, how many came within 25%, minutes by
  kind, and features with their enablers as one share: the mix that came out. Its `credits`
  part lists each item's minutes and credits, estimate beside actual, and the run's totals. The
  figure counts every session's spend on the account, so an item whose window overlaps another's
  is marked `overlaps`: their actuals double count the shared spend. Put it in the final message
  and the state file.
- The run's spend in the final message is the whole chat's over the run plus every worker round's
  (`mine.py <run> --chat <the chat's debug-log folder>`), not the sum of item credits: item windows
  leave out the spend between items, and a chat's own figure leaves out its workers.
- Build the final message's Not approved and Follow-ups lists at report time from the item's
  commits and the recorded rulings, never copied from a plan or a compaction summary: each line
  names its source and the ruling it was checked against, and a line that goes against a ruling
  is reported as a gap with what closes it, never as a choice.
- Before the final message, write each `not approved` choice and each pattern to discuss into the
  file the repository keeps them in (its plan, map or state file); the final message points there
  and never holds their only copy.
- The report's `left_open` lists items started more than a day ago and never closed. Drop each
  (`estimates.py drop`), since an `end` now would log the days it sat open; left alone, every
  later item is marked as overlapping it (2026-11-05: 19 such items, 10-25 to 11-03).
- Regenerate the pace table with `estimates.py kinds` and add the run to its runs table.
- Run the tests after changing the script: `python3 -B scripts/test_estimates.py`.
