# Render check

Look at the rendered result before calling it done. Commands are for macOS.

1. Screenshot the whole page. Headless Chrome captures only the window, so make the window taller
   than the page:

   ```sh
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
     --hide-scrollbars --window-size=1360,3000 --screenshot=/tmp/render/full.png "file://$PWD/page.html"
   ```

2. Crop each panel at the width it will be read at, and open the crops. `--cropOffset` takes the
   vertical offset first:

   ```sh
   sips --cropToHeightWidth 900 1360 --cropOffset 1480 0 /tmp/render/full.png --out /tmp/render/panel.png
   ```

3. Look for text cut off at a figure's edge, labels that overlap, and anything that breaks the
   legend.

4. For a pass that changes several things, list each change and name the view that shows it; the pass is done only when every change shows in its view.

## Traps

- Quick Look thumbnails (`qlmanage -t`) show only the top of a page, so a clean thumbnail says
  nothing about the rest.
- SVG text with `text-anchor="middle"` near a figure's edge spills past the `viewBox` and is clipped
  without warning. Move it inward, or anchor it at `start` or `end`.
- A page height measured by an inline script comes out short when images have not loaded yet (one
  page measured 206 px). Give every image an `aspect-ratio`, or a width and height.
- Chrome can break a long command at a hyphen, between `--` and the flag name. Set
  `white-space: nowrap` on commands and put a `<br>` where a break is wanted.
- Headless Chrome `--virtual-time-budget` on a page with infinite animations can screenshot at time
  zero, with everything still hidden. Check motion with `agent-browser`, waiting for the state itself
  (`wait <selector>` or `wait --fn` on the class that marks it, or `transitionend`), never a fixed
  delay: a shot after a timer catches a transition halfway and reads as a bug. A state the shot
  missed is unchecked, not taken from the source. For final states, give the page a `?still` switch
  that turns animation off.
- A scripted walkthrough gives false results unless it acts like a user: use `agent-browser click`,
  not an `eval`'d `.click()`, which fires no `pointerdown` and so fails outside-click handlers; wait
  for the new element, not a selector the outgoing one still matches; stop at the first timed-out
  wait instead of reading the null-element errors after it; and wrap `eval` code in a block, since
  a top-level `const` fails as already declared on the next call.
- An inlined SVG filled with `url(#id)`: stripping `id` attributes breaks the fill, and a gradient
  defined inside a `display:none` slide paints nothing for later copies that share its id. Give each
  inlined copy its own ids.
- A delayed CSS animation shows the element's unanimated style until it starts, so a loop can open
  on its end state. Set `animation-fill-mode: both`.
- VS Code's integrated browser pauses scroll and animation callbacks on a hidden page, and refuses
  `file://` URLs outside trusted folders: serve the folder over loopback instead.
- A render helper injected Google Fonts into a self-contained page: check the network requests of
  the rendered page, not only the source.
- A regenerated `file://` page can load from cache: add a query string that changes each time.
- Layout measured when a page mounts does not rerun when the viewport changes: reload after
  resizing.
- A screenshot tool can capture only a corner of the page: check the image's size against the
  viewport.
- A scroll test needs a page with room to scroll and a positive control that shows it moved.

## A .pptx on this Mac

Run `slide-pictures deck.pptx [folder]` (the dotfiles' `~/.local/bin`): PowerPoint draws each
slide, so its fonts are the deck's own, and the pictures land in `/tmp/slide-pictures/<deck>/`
unless a folder is given. It needs PowerPoint and Poppler, and says why when it fails.
