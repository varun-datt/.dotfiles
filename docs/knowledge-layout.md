# Knowledge layout: where each kind of knowledge lives

Which folder each kind of knowledge goes in, for my two kinds of repository, and which layer (personal agent files, wiki, repository) owns what. Settled with the owner on 2026-10-23 and 2026-10-24. The research behind it, and the trade-offs, are in [distillation.md](distillation.md).

## Two families

**Knowledge repositories** (the wiki, a work knowledge repository) follow PARA ([Forte](https://fortelabs.com/blog/basboverview)): `00-inbox/`, `10-projects/`, `20-areas/`, `30-resources/`, `40-archive/`, plus `README.md`, `AGENTS.md` and `.agents/skills/` at the root. Number prefixes keep these folders above the cloned repositories, whose names start with a letter.

**Standalone repositories** (an application, these dotfiles) follow the common standards: `README.md`, `AGENTS.md`, `.agents/skills/`, `docs/` for what is true now, `docs/decisions/` for why (one [MADR](https://adr.github.io/madr) file per decision), and `research/` at the top level for dated investigations (`YYYY-MM-DD-topic.md`, probes in `YYYY-MM-DD-topic/`). There is no how-to or explanation folder: procedures are skills.

Each repository says which family it is in one line of its `AGENTS.md`: `Layout: knowledge (PARA).` or `Layout: standalone.`

| Kind of knowledge | Knowledge repository | Standalone repository |
| --- | --- | --- |
| Rules that always apply | `AGENTS.md` | `AGENTS.md` |
| How to do something | `.agents/skills/` | `.agents/skills/` |
| What is true now | `20-areas/` (responsibilities), `30-resources/` (topics) | `docs/` |
| Why it is like this | dated `type: decision` notes in the area or project | `docs/decisions/NNNN-slug.md` |
| What happened | dated `type: event` notes in the area or project | git history; a `docs/` page only if needed |
| Open questions, research | `10-projects/<topic>/`; `00-inbox/research-<topic>/` until it has a project | `research/`, unless a knowledge base covers it |
| Finished work | `40-archive/` | git history |
| Not sorted yet | `00-inbox/` | the plan or issue tracker |

## Tied knowledge bases

A knowledge base lists the folders it covers in its `.amc/covers.json`; AMC and `knowledge_home.py tie` (distill skill) read it the same way, tracing a worktree to its main checkout and taking the longest listed folder, and a folder two knowledge bases list is tied to neither. In a covered code repository, learnings, gotchas, research and notes go to the tied knowledge base; a record stays in the repository only if every reader of the repository may see it and something the repository runs reads or cites it, a code change there could make it false, or anyone working there would act wrongly without it (owner, 2026-11-24; research: the wiki's `00-inbox/research-knowledge-base-ties/2026-11-24-r2-repo-versus-knowledge-base.md`). This comes before the table above.

Two checks enforce it, both from `knowledge_home.py`: the agent pre-tool-use hook refuses an agent's write, and a global git pre-commit hook (`hook.knowledge-home` in the git config, beside each repository's own hooks) refuses a commit. Each refuses a new file under `research/`, `notes/` or `.scratch/`, a new dated note outside a decisions folder, a new gotchas or learnings file, and a line added to a gotchas file that names no file in the repository. Only the owner bypasses the commit check, with `git -c hook.knowledge-home.enabled=false commit`. A file written from a terminal (a redirect, `sed`, a script) passes the write check, so the agent post-tool-use hook looks at the repository's changed files after each terminal command and tells the agent which belong in the knowledge base, once per file version. The agent `skip-checks` hook refuses an agent's git command that skips git's checks (`--no-verify`, `commit -n`, a switched-off hook or `core.hooksPath`, `HUSKY=0`, `SKIP=`) and one through Apple's `/usr/bin/git`, which ignores config-based hooks. Known gaps: Cursor's agent writes reach only the commit check, an agent command that only `cd`s into a repository through a script is not followed, and a commit by a program that is not git (a library, a web page) runs no hook.

## Research in a knowledge repository

Research is the project it serves, in `10-projects/`. Until it has one it waits in `00-inbox/research-<topic>/`. When it is finished it moves to `40-archive/`. A repository that keeps answered questions on purpose (as a record of what was asked) keeps them in the archive rather than deleting them.

## A product with a plan

A product that outlives one release (an application, a service) is an area with one project per release or separate effort, so the plan of each finite outcome can close while the product goes on:

- **The area**, `20-areas/<context>/<product>/`, holds what outlives a release: the summary, standing rules, gotchas, design pages and the decisions later releases still follow.
- **Each release or separate effort is a project**, `10-projects/<product>-<name>/`, whose main note has `goal`, `due`, `repository:` (the code it builds, when there is one) and `area:` (the area folder). Its plan (`backlog/`, in Backlog.md's format, which AMC reads and writes), its research and the decisions only it needs live in it.
- **One item code per product**, shared by all its projects and never reused, the archive included, so an item keeps its name when it moves.
- **More work for the same release is a milestone in its plan**, never a plan inside the project's folder, which AMC does not read.
- **Closing a project:** each unfinished item moves to the next project's plan with its code, or is archived in Backlog.md; what later releases still follow moves to the area; then the folder moves to `40-archive/`.

The validator's `plans` rule enforces the shape where a knowledge base switches it on: a nested plan, an `area:` line with no area, an open item in an archived plan and a code two projects of one product share are errors.

## Dated history: typed notes, not a timeline folder

In a knowledge repository, a decision or event is a note named `YYYY-MM-DD-slug.md` inside the area or project it concerns, with `type: decision` or `type: event` in its front matter. Decisions and events that concern the whole repository go in an area for the repository itself, together with its `gotchas.md` (one line per wrong answer: date, wrong answer, right rule, what now prevents it).

There is no timeline folder. The timeline is a generated view over these notes: a Dataview query in an Obsidian vault, the repository's own dashboard elsewhere. When decisions had numbers before, the number is kept as `id:` in the front matter so old references still resolve.

A decision note uses MADR's sections: context, decision, why (with the options passed over), consequences. An event note says what happened, why, what was done, and what to do next time.

**Postmortem option.** For an event that is an incident, the agent offers Google SRE's postmortem template instead of the short event note when the incident meets any of the common postmortem triggers: user-visible downtime or degradation beyond a threshold, data loss of any kind, on-call intervention (rollback, rerouting traffic), resolution time above a threshold, or a monitoring failure, usually meaning the incident was found by hand ([Google SRE book](https://sre.google/sre-book/postmortem-culture/)). Any stakeholder may also ask for one (same page). Otherwise the short event note is enough.

## Adopted research

When a design adopts research (a standard, a method, a paper), the file that uses it links to the source and to the research note, and a line naming it, what it is for and where it is used goes to the wiki inbox, so I can find it to learn from.

## The wiki is the front door

The wiki is the one place where I get at least a high-level view of everything in my life (owner, 2026-11-02). Every project, area and system I have (an application such as AMC, the skills and knowledge set-up, a home, a health topic) has a summary note in the wiki that reads on its own: what it is, where it stands, the key decisions and what comes next, with links to the full detail wherever it lives (a repository's `docs/` and `research/`, the dotfiles' skills and knowledge master, the work knowledge repository).

- A summary restates enough to be understood without opening anything else. The detail of each fact keeps one home, and the summary links to it rather than copying it.
- A lasting note (a summary, decision, area or project note, skill or instruction) keeps what stays true: decisions, reasons, learnings and where to look. A value that changes on its own (a price, a version, a release or support status, a ranking, a count) appears there only as a link to its live source with the date it was checked; the values themselves stay in a dated snapshot (a research note, a report) that says when it was read.
- Work appears in the wiki only in general terms (roles, kinds of work, how I work), with a pointer to the work knowledge repository, which keeps its own readable summaries by the same rule. The commit guard stays on the wiki.
- Summaries are kept current by steps that already run, not by a new chore. `distill` captures a `summary` line when a session changed what a summary says or found something with no summary yet, and the wiki's inbox triage applies it. The validator's `summaries` rule warns (`SUMMARY_STALE`) when a summary note is older than a wiki note it links to, and the weekly review lists those warnings. Detail outside the wiki has no date the validator can read, so for it `distill` is the only signal.

## Which layer owns what

| Knowledge | Goes to |
| --- | --- |
| What a program or agent reads to act: rules, skills, settings | dotfiles (this repository) |
| What I read to think, learn or grow, and a readable summary of everything else | the wiki |
| A preference | its setting in dotfiles; its reasoning in the wiki |
| Machine state and caches | neither |
| Anything private or from work | never this public repository |

## How agents find this

- My personal `AGENTS.md` carries a short routing table: which kind of knowledge goes where, and the rule to read a repository's `Layout:` line first.
- Each repository's `AGENTS.md` has its `Layout:` line and links its own homes.
- The `distill` skill applies the layout when a session ends ([references/layout.md](../dotfiles/dot_agents/skills/distill/references/layout.md)).
- A pre-commit check in this repository blocks secrets and employer identifiers. The agent hooks and the global git hook enforce tied knowledge bases (above).
