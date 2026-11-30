---
name: visual-house-style
description: "House rules for anything visual someone will look at: decks, HTML pages and reports, infographics, diagrams, images and video, and the screens of apps and dashboards. Audience approach (plain or metaphor-led), slide versus notes, numbers and baselines, honest charts, one meaning per encoding, neutral option comparisons, exception-based attention and interaction patterns, checking the render. Use when creating, restructuring or reviewing any of these, alongside the format skill."
---

# Visual house style

These rules hold for every format. The format skill (`pptx`, `visual-explainer`, `storytelling-viz`,
`concept-art`, `video-production`) says how to build the thing.

## Palette and type

- Palette follows the mood the piece is for. Calm and trustworthy (documents, reports, screens people work in): brand anchor `oklch(0.400 0.110 250.0)` — blueprint ink, accent `oklch(0.650 0.146 60.0)` — editorial gold, and never neon cyan on dark, gradient mesh, or the violet family (`#8b5cf6`, `#7c3aed`, `#a78bfa`, `#d946ef`). Polished and modern (dashboards and status views the user watches): Aurora Indigo by default, or Metal or Frost; violet allowed ([palettes](references/palettes.md)). Excitement (a launch meant to get people trying something): bold is right — dark ground, saturated colour, glow, gradients. Another mood, or unsure: ask what the piece should make people feel.
- Type: system stack by default. IBM Plex Sans / IBM Plex Mono only when the artifact will certainly be viewed online.
- No font or script CDN in a self-contained artifact. Assume the network is blocked.
- Default density: compact.
- Type holds across genres; layout does not.
- Check text contrast against its background (WCAG AA) wherever the palette is applied.
- Attention is exception-based: a normal state is quiet; colour, motion, badges and sound go only to what needs the user. Rules, and where they stop applying: [attention-and-interaction](references/attention-and-interaction.md).

## Approach for the audience

- Offer the user two approaches and let them choose either or both:
  1. **Plain:** the audience's plain words, one term per concept, no metaphors for system parts.
  2. **Metaphor-led:** a metaphor carries the mechanism, with one mapping fixed in a legend and used
     on every panel, and the plain system diagram beneath each picture. Prose still names system
     parts plainly.
- For instructions people will follow, recommend plain: titles name the real thing (the skill, the
  repository, "user story"), and a metaphor stays in the hook if anywhere.
- For a mixed audience (non-technical people and architects), give each panel two layers: the
  picture with a one-line takeaway, then a small "For architects" strip of boxes and arrows.
- Prefer a metaphor the field already uses; a vendor drawing the same picture is evidence it
  carries. Catalogue: [references/metaphors.md](references/metaphors.md).

## Slide versus notes

- The slide carries the message and its evidence. Method, data sources, formulas, unit conversions, pricing basis, internal names, and control or comparison groups go in the speaker notes.
- One headline number per claim; at most one money figure per slide.
- Every headline number states what it measures, its unit and its baseline. When numbers on one slide use different baselines, put each baseline in its label.

## Order and placement

- Problem-first or answer-first are both fine; the one-line answer must be reachable from the first slide, in its title or its notes.
- A supporting metric goes on the slide whose claim it supports, never wherever there is space.

## How-to and launch pieces

- Show only what the reader installs, types or decides. Parts they never invoke, optional modes,
  definitions and background notes go behind the link, on the architects' version too.
- Open each phase with a highlighted box holding the exact command or prompt, and put prerequisites
  in a small highlighted box at the top right. That colour means "do this" and nothing else.
- Parallel panels have the same parts in the same order and share one grid, so their rows line up.
- The headline says what to do in plain words and names the product; the name is its only emphasis.
- The colour key is one small line under the title.
- Steps name who acts and use the imperative for what the reader types. They say what results
  ("records the plan you approve"), not how ("as a Task"). A prompt shown must read like speech.
- Use the organisation's names for roles and things: SME, user story, the repository's real name.
- Technical pieces are pictures first: an icon per piece, labels of one to three words.
- Logos and icons in a piece others may see come only from CC0 or MIT sets, with the set's notice
  kept; check each icon's own licence where a set allows exceptions (Simple Icons does). That
  leaves out share-alike sets (OpenMoji) and sets whose terms forbid use in apps (unDraw). Cloud
  vendors' icons and other marks under vendor terms go only in private pieces.
- For a piece meant to excite, render two or three bold palettes on the real piece, side by side,
  and let the user pick by number.
- The post that carries the image: bullets with bold lead-ins, each command in code and each link
  in full, the same commands as the image, no general notes.

## Encodings

- One visual variable, one meaning, across the whole piece. If size means "batched" on one panel,
  nothing else is large anywhere: big trucks drawn as ordinary traffic read as batches.
- Draw separate things separately and the shared thing as what they stand on: two databases on one
  server are two roads on one bridge. Contention is strain through the shared structure, never
  traffic crossing from one road to the other.

## Comparing options for a decision

- Neutral unless asked to recommend: equal size and weight, the same rows for every option, status as
  an outline chip with a word rather than a red or green verdict, no ranking, no "recommended" badge.
- Split the durable from the disposable: the mechanism goes in a generic explainer that outlives the
  decision; the options and their status go in a proposals piece that expires once it is decided.

## Numbers on non-technical visuals

- Ask before putting numbers on a picture for a non-technical audience. Without them, show direction
  with unlabelled bars, such as a long bar against a short one for "time each write takes".
- Label an example number as illustrative and check it before drawing it. "100 at once at 150 ms,
  10 at once at 10 ms" is also a throughput claim: about 667 against 1,000 a second.

## Accuracy

- Draw only mechanisms that are verified. An unconfirmed detail stays off the picture and goes in
  the notes.
- A reassurance in a picture is a claim like any other. "Waiting in the queue, nothing lost" needed
  the queue's retention checked, and was wrong for a compacted topic.

## Honest charts

- Never raise a bar axis above zero to make a small share visible; use a separate panel with its own scale, a tighter top, or value labels.
- When one outlier would dominate a small chart: cap the axis at the normal range, draw break marks on the clipped bar, print its true value, explain it in the notes.
- When the point is a step change, draw each period's median as a labelled dashed line.
- A proxy is not the measure: a count of sampled intervals in which something happened is not how long it lasted. Use the measure the claim is about, or name the proxy.

## Screens people work in

- Attention is exception-based: a normal state is quiet or absent, and colour, motion, badges,
  sound and notifications go only to what needs the person. Where that stops applying (the
  person's own action, a monitor that may have died, newcomers, supervised automation) and the
  patterns that go with it: [references/attention-and-interaction.md](references/attention-and-interaction.md).
- Engaging and quiet together: rich identity, quiet status; pictures only when tied to data;
  motion only when it is the information, always with a static equivalent. Same reference.

## Before calling it done

- [ ] Rendered and looked at: a full-page screenshot, then a crop of each panel at the target size
      ([references/render-check.md](references/render-check.md)). No text clipped at a figure's edge.
- [ ] Every legend mapping holds on every panel; no visual variable means two things.
- [ ] Every command and prompt in the image matches the post exactly.
- [ ] Parallel panels line up row for row.
- [ ] Every slide fits without scrolling at the smallest target screen, and in dark mode if the host has one.
- [ ] Every number traces to a source named in the notes.
- [ ] Nothing on a slide needs the notes to be understood.
