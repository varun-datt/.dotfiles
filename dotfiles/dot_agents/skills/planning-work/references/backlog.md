# Keeping a backlog

The standard for recording, closing and reviewing work to do, in any repository. Research behind
it, in `~/sandbox/personal/agent-mission-control/research/`: `2026-11-20-backlog-practice-single-repo.md`
(31 sources), `2026-11-20-backlog-practice-by-repo-type.md` (27 sources), and
`2026-11-20-backlog-analysis.md` (AMC's backlog measured against them).

## Rules

1. **One home per item.** Work to do lives in the repository's one backlog home (the table below);
   a plan, an ideas file, a run log or a tech-debt list only points to it. A chat working in its
   own branch or worktree searches the default branch's backlog (`git grep <words> main --
   backlog/`) before saying whether an item exists or recording a new one, since other chats
   merge items after its copy was made.
2. **Record an item only when it is worth the time and credits to investigate and work on**, with
   that reason in one clause. One below the bar is named once in the reply and not recorded; there
   is no someday list unless the owner keeps one.
3. **Ready means one session, one outcome.** The item says why it matters, what done looks like as
   checks, and where in the code or notes to start. An item too big for one session is split before
   it starts; the plan is written when work starts, not when the item is recorded.
4. **Few statuses, each with a way out:** To Do, To try (the owner checks it, with the steps in the
   item), Done. There is no partly-done status: when a session ends with work left, what was built
   is Done and what is left becomes a new item with its own text. A dropped item is deleted, with
   the reason in the commit.
5. **Done leaves the open list** in the commit that sets it Done (Backlog.md: `backlog/completed/`;
   a knowledge repository: the project moves to `40-archive/`). Git history keeps the rest.
6. **Labels: one meaning per prefix, as few as a view or a rule uses.** Size (`size:S`, `size:M`,
   `size:L`) and a gate mark are enough for most repositories; order comes from milestones and
   dependencies, not from labels.
7. **Tech debt is an item** labelled `debt`, under the same bar (rule 2), not a separate list,
   unless the repository has no backlog (the table below).
8. **A milestone is one outcome, named by what is then true,** with a done-when check the owner
   can run in minutes; never a plan group, a phase ("feature complete") or one feature, which is
   an item. One milestone is open (now) and one is next; each holds what one to two weeks at the
   measured pace can finish. Milestones carry no dates; an appetite (days before scope is cut)
   is the limit when one is wanted. Items with no milestone are Later, reviewed when a milestone
   closes: promoted into the next one, kept, or deleted once kept untouched through two reviews.
   An item goes into the milestone whose done-when it moves toward; when none does, propose a new
   milestone with its done-when rather than the nearest one, so the milestone shows what must
   finish before an outcome is usable.
   Retire a milestone by archiving it, so Done items that name it stay readable. Research:
   `2026-11-21-milestones.md` in the folder above.
9. **Combine before adding.** Whenever an item is added, updated or moved, check the backlog for
   items that overlap it and propose combining them into one item that solves the whole problem;
   a case an existing item covers is added to that item, not recorded again.

## Where the backlog lives

| Repository kind | Home | An item ends in | Review |
| --- | --- | --- | --- |
| Software repository tracked in files (AMC) | `backlog/tasks/`, one Backlog.md file per item | `backlog/completed/` | weekly |
| PARA knowledge repository (the wiki) | `- [ ]` tasks in the project or area note; recurring tasks in areas | the ticked task; the project moved to `40-archive/` | the knowledge repository's weekly review |
| Repository tracked in an outside tracker (Azure DevOps, GitHub Issues) | the tracker; the repository holds only notes for the item in progress | the tracker's closed state; the notes deleted | the tracker's |
| Multi-repository workspace | each item in its own repository's home; a tracker board spans them | as its home | one weekly review across them |
| Dotfiles, skills and instructions | no backlog; a short tech-debt list only for rows worth fixing | the row deleted when fixed | at the weekly review when rows exist |

## The weekly review

Once a week, or when the owner asks, list only what needs a ruling, each with a recommendation;
the owner rules by exception:

- items waiting on the owner's try for more than three days, and To try items with no try steps;
- the next items in order that are too big for one session or too thin to start from;
- items untouched for four weeks or more: still worth it, or delete;
- anything left outside the one home (an ideas file, a debt list, a plan's run log): make it an item
  or delete it;
- Done items still in the open list: move them;
- an open milestone with nothing left but its check, or no milestone open: run the check and
  review Later (rule 8).

A review that finds nothing says so in one line.
