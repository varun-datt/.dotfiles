# Attention and interaction

Rules for interfaces people work in: apps, dashboards, status lines, review pages. Evidence and
sources: the wiki note `00-inbox/research-interaction-patterns/findings-attention-and-patterns.md`.

## Exception-based attention

The owner's rule (2026-10-25): attention goes only to what is important; "if nothing is shown
(example no checkmark), it should mean things are ok". Process control says the same: "a good HMI is mostly gray, and color
means something is wrong" ([ISA-101 guide](https://hmilibrary.com/standards/isa-101.html)).

- A normal state is quiet or absent: no green tick for success, no badge for "all fine".
- Colour, motion, sound, badges and notifications go only to what needs the person: a failure, a
  question, a stall, a cost, a step that cannot be undone.
- Before adding anything that draws the eye, say why it matters. If it would not be missed, leave
  it out.
- A cost is never shown in the colour of "fine".

Where it does not apply, and what to do instead:

- **The person's own action.** Show that it worked (a sent message appears, a saved setting holds).
- **Silence could mean the monitor died.** Keep a liveness signal: when each source last answered,
  on request or quietly; a stale source is itself an exception.
- **A newcomer must learn what normal looks like.** Keep status reachable on request, by shape,
  position or text; never by colour alone.
- **Automation the person supervises.** Its state and recent actions stay one click away, and every
  exception links to them, so the person does not fall out of the loop.

## Engaging visuals within quiet attention

A view can be rich and still quiet. Evidence: AMC's note
`research/2026-11-07-apps-visual-cues-evidence.md`.

- **Rich identity, quiet status.** Position shows structure; a logo or icon with a short label says
  what a thing is; one reserved hue, plus a shape and words, marks an exception. A unique feature
  pops out and a mix of features does not ([Healey](https://www.csc2.ncsu.edu/faculty/healey/PP/)),
  and colour pop-out fades under load (Haroz and Whitney 2012), so keep colour variety low across
  the whole view. Logos sit in neutral ink while working and
  take full colour on focus or in detail.
- **Pictures only when tied to data**: a logo per service, a pictograph per kind of payload,
  illustration only where it shows data or fills an empty state. Decorative pictures distract and
  confuse ([Haroz, Kosara and Franconeri 2015](https://osf.io/7mdw5/download)).
- **Motion only when it is the information** (change over time, a replay, a playhead) or a short
  transition the person starts. One non-looping cue for a new exception; nothing ambient at rest.
  About 150 to 400 ms for interface moves and about 1 s for a staged data transition
  ([Carbon](https://carbondesignsystem.com/elements/motion/overview/),
  [Heer and Robertson 2007](https://idl.cs.washington.edu/files/2007-AnimatedTransitions-InfoVis.pdf)).
  Every animation has a static equivalent, can be cancelled, and respects reduced motion
  ([Apple HIG](https://developer.apple.com/design/human-interface-guidelines/motion);
  [WCAG 2.2.2](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html) for motion over
  5 s).
- **Motion in apps**: a change of view animates (the View Transitions API); a spring goes only on
  what the person drags or on something that settles (a star, a toast); an action from the
  keyboard changes at once, with no open or close animation
  ([Raycast](https://www.raycast.com/blog/the-new-raycast),
  [mironsoft](https://www.mironsoft.de/en/blog/spring-easing-with-linear-function)).
- **Loading**: a skeleton only for data from outside the app, shown after a short delay (about
  300 ms) so a fast load never flashes; local data appears at once
  ([NN/g](https://www.nngroup.com/articles/skeleton-screens),
  [progress indicators](https://www.nngroup.com/articles/progress-indicators)).

## Patterns

A pattern that holds beyond one app gets a row here; an app's own list says how it applies the row.

| Pattern | Rule | Source |
| --- | --- | --- |
| Progressive disclosure | Show what most visits need; defer the rest one click away; at most two levels; label the way to the second | [NN/g](https://www.nngroup.com/articles/progressive-disclosure/) |
| Answer first | Status text and summaries lead with the state and what needs the person; detail after | [NN/g](https://www.nngroup.com/articles/inverted-pyramid/) |
| Indicator or notification | A state of one item is an indicator beside it; interrupt only when the person must act now | [NN/g](https://www.nngroup.com/articles/indicators-validations-notifications/) |
| Progress by wait | Nothing under a second; a spinner for 2 to 10 seconds; beyond that, steps or progress and a Stop | [NN/g](https://www.nngroup.com/articles/progress-indicators/) |
| Undo over confirm | Reversible routine actions get undo; confirm only the irreversible or costly, and say what will happen | [Raskin](https://alistapart.com/article/neveruseawarning/), [NN/g](https://www.nngroup.com/articles/confirmation-dialog/) |
| Recognition over recall | Offer the commands, names and values instead of asking the person to remember them; shortcuts for experts alongside | [NN/g](https://www.nngroup.com/articles/recognition-and-recall/) |
| Resizable panes | A side panel whose content varies gets a window splitter: arrow keys move it, Enter collapses and restores, its size is kept | [WAI-ARIA APG](https://www.w3.org/WAI/ARIA/apg/patterns/windowsplitter/) |
| A picture wider than its pane | Do not fit it all when that makes text unreadable, nor centre on an arbitrary middle: open at the first item that matters, top-aligned, never below a readable zoom; check it at the narrowest width | AMC's Lens (a10), 2026-11-09; not researched |
| Labels on lines | Try candidate spots along each line, from the middle outwards, and take the first that covers no node and no earlier label; check overlap on the rendered page, since a text-width estimate can be wrong | AMC's Lens (a10), 2026-11-09; not researched |
| Cursor on open | A view the person opened on purpose puts the cursor where they will type next (a waiting question's first answer before the message box); never on a view that opened by itself, never while a dialog is open, and never taken from a control the person is using | [BOIA](https://www.boia.org/blog/accessibility-tips-be-cautious-when-using-autofocus), [VA.gov](https://design.va.gov/accessibility/focus-management), VS Code's chat input; AMC, 2026-11-24 |
| Free-form answer box | An answer that may run past one line gets a box that grows with its words to about 10 lines, then scrolls; in a chat, Enter sends and Shift+Enter adds a line | [GOV.UK text input](https://design-system.service.gov.uk/components/text-input/), [VS Code](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/contrib/chat/browser/widget/chatContentParts/chatQuestionAnswerEditor.ts); AMC, 2026-11-24 |
| Say where a click lands | A proposal that changes what a click does names where the person ends up and what happens to the view they were on, shown as a before-and-after picture; a click that takes them out of the view they were working in is a change of context, even when the place it lands is the one asked for | [WCAG 2.2, change of context](https://www.w3.org/TR/WCAG22/#dfn-changes-of-context); AMC, 2026-11-26 |
| Made things open as tabs | Something made to be read or used (a drawn page, a report, a deck, a chart, a diagram) opens in a tab with its source one switch away, or full screen in place, never in a dialog, which is for decisions, required input and urgent errors; where it was made it stays visible, offers Open as tab (a modifier opens it beside) and full screen, a pin opens it rather than a copy, and an earlier showing of one shown again folds to one line | [Carbon modal](https://carbondesignsystem.com/components/modal/usage/), [Apple modality](https://developer.apple.com/design/human-interface-guidelines/modality), [Atlassian modal dialog](https://atlassian.design/components/modal-dialog/usage); applied in AMC-366 |
| Two frames for what an agent makes | A block of a reply acted on as a whole (a diagram, a code block, a table, a picture) gets a block frame: a light box and a small action bar shown on hover, keyboard focus and always on touch, never the only way to an action. A thing that exists outside the message (a canvas, a made file) gets an object card with name, kind and thumbnail, one to three actions and a More menu. Plain text stays plain; what earns a frame is the thing's own identity, not its content kind | [NN/g cards](https://www.nngroup.com/articles/cards-component/), [Material 3 cards](https://m3.material.io/components/cards/guidelines), [Primer card](https://primer.style/product/components/card), [Claude artifacts](https://support.claude.com/en/articles/9487310-what-are-artifacts-and-how-do-i-use-them), [Chrome copy button](https://developer.chrome.com/docs/modern-web-guidance/guides/ui-components/copy-button), [WCAG 1.4.13](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html); AMC, 2026-11-27 |
| One action order on every frame | Every frame, its pin and its tab offer what applies in one order with one wording: Pin, Open as tab (a modifier: beside), Full screen, Mark up or Point at, Copy, More. Keep the list as one table in code, write the reason beside any action a frame leaves out, and test every bar against the table | [Microsoft Teams card design](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/design-effective-cards), [Material 3 cards](https://m3.material.io/components/cards/guidelines); AMC, 2026-11-27 |
| Edit in a dialog, point in place | Markup that makes a new picture is a short editor ending in Done or Cancel, opened from the picture wherever it shows; pointing that leaves a note on a part happens in place, collects notes sent together, and keeps each part as a W3C Web Annotation selector (quote, CSS selector, `#xywh=`, `#t=`) | [Apple Preview markup](https://support.apple.com/guide/preview/annotate-an-image-prvw1501/mac), [Figma comments](https://help.figma.com/hc/en-us/articles/360041068574-Add-comments-to-files), [W3C Web Annotation](https://www.w3.org/TR/annotation-model/), [Media Fragments](https://www.w3.org/TR/media-frags/), [Cursor design mode](https://cursor.com/docs/agent/design-mode); AMC, 2026-11-27 |
| Framed things stay outside a fold | A folded reply keeps every framed thing shown, in order with the line that introduces it, and folds only the plain text around it | AMC, 2026-11-27; not researched |
| A click opens, a drag selects | A plain click on a picture or diagram opens it; a click that ends a drag or a text selection, or lands on a link or button, does nothing. On a zoomable canvas a drag selects its text, and Space-drag or a middle-button drag pans | [Figma shortcuts (Space + drag pans)](https://www.devlinpeck.com/downloads/figma-keyboard-shortcuts.pdf); AMC, 2026-11-27 |
| Shown once | Something already shown framed in a place (a picture in a reply) is not listed again beside it (in that turn's list of made files) | AMC, 2026-11-27; not researched |
| Problem lifetime | A problem is loud only while it is true and the person's to act on. Once fixed, replaced by a newer attempt, or being handled by the system or another role, it folds to one quiet line saying which, with the time, that opens to the full text and what fixed it; it never just vanishes from a record the person reads. The thing that ends it names it by a shared key, so the view decides from the record alone | [FAA AC 25.1322-1](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25.1322-1.pdf) (lives while true); [ISA-18.2 states via Iconics](https://documentation.iconics.com/v10.98/Content/Alarming/Alarm%20Server/Alarm%20References/alarm-state-transition-diagram.htm) (return to normal); [Carbon notification](https://carbondesignsystem.com/components/notification/usage/); AMC, 2026-11-27 |

## Check before calling a screen done

- [ ] Every coloured or moving element is an exception someone must act on or know about.
- [ ] Each picture or logo stands for data; each animation has a static equivalent.
- [ ] With everything fine, the screen is calm: no success marks, no idle badges.
- [ ] Each exception says what happened and offers the next step.
- [ ] A quiet source can be told apart from a dead one.
