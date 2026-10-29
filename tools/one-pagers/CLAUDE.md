# tools/one-pagers/ — one-page PDFs for prospects

One HTML page per one-pager, printed to an A4 PDF by headless Chrome. The
dark header art is the website's voice-agent sphere drawn as a planet
(`hero.html` + `sphere.js`, the same engine as the `nairon-statics` skill);
every word stays real text in the PDF, so links click.

| Page | For | Variants |
|---|---|---|
| `podcast-guest-midnight.html`, `-cards.html`, `-editorial.html` | Three alternative designs of the same page (variant d copy, 2026-10-29): all-dark and centred with the planet as a horizon; paper with a dark hero card and white cards; all-paper report style with hairline rows and a dark CTA band | none |
| `podcast-guest.html` | People who reply yes to a podcast invite | `?v=a` we + family portfolio, `?v=b` we, no family, `?v=c` third person, `?v=d` About Nairon in three paragraphs, Mahan's draft (About block only) |

## Commands

    tools/one-pagers/build.sh podcast-guest a b c d # -> out/podcast-guest-{a,b,c,d}.pdf
    tools/one-pagers/build.sh podcast-guest         # -> out/podcast-guest.pdf (variant a)

    python3 -I tools/one-pagers/measure.py tools/one-pagers/out/podcast-guest-d.pdf   # gaps on the letters

Needs Google Chrome in `/Applications`, python3 and ffmpeg (for measure.py).
`.page` hides overflow, so a page that runs long still prints as `1 page`
with the bottom cut off: look at it (`sips -s format png -Z 1300 out/<file>.pdf
--out <png>`) and measure it. Spacing is one major gap between groups (48 px
on the letters in the header) and one minor gap inside a group (about 19 px).
The paper's two groups spread evenly over what the header leaves.

## Files

- `<page>.html`: the page. `<meta name="stage">` holds the header art query
  (band `w`/`h`, planet `cx`/`top`/`d`, scrim `sw`/`sx`/`sy`); `build.sh`
  draws it to `img/stage-<page>.png`, which the page uses as its background.
  The header's height follows its content; the art is drawn taller (700 px)
  and pinned to the bottom, so the planet keeps its place above the bottom
  edge. Keep the planet clear of the left text column (About max 530 px).
- `measure.py`: prints each band of ink and the gap above it, in CSS px.
- `hero.html`, `sphere.js`: the header art. `img/`: Geist woff2, the logo
  PNG (used as a CSS mask, the period drawn in blue), host photos.
- `out/`: the built PDFs, committed so anyone can pull and send them.

## Rules

- A4 is 794 x 1122 CSS px with `@page { size: A4; margin: 0; }`; the page
  must stay one page.
- Brand: Geist only, sentence case, no grey text, no em dashes.
- The title and the subheadline are one line each (Mahan, 2026-10-29); size
  them to the 682 px column by measuring the rendered width, not by eye.
- Podcast pages never pitch or describe the leasing service. Positioning
  (Luka, 2026-10-28): Luka and Mahan are property management operators with
  a tech and AI background; don't say what Nairon sells.
- The recording is a dedicated hour; the intro call is 20 minutes. Don't
  name the call platform.

## Gotchas

- Chrome's PDF output breaks `background-clip: text` (renders a box) and
  `box-shadow` (grey rectangles). Use solid colours and borders.
- The sphere is WebGL: the art render needs `--enable-unsafe-swiftshader`
  (build.sh passes it). A global `const top` in `hero.html` collides with
  `window.top` and renders black; the variable is `y0`.
- Read `h`/`w` from the stage query anchored on `&h=`/`&w=`, or `sw=`
  matches first.
- Chrome's PDF drops a semi-transparent radial gradient painted on a rounded
  box (the cards CTA glow vanished); put the glow on its own clipped layer.
- On a page whose art covers the whole sheet (midnight), the CSS-masked logo
  printed with a faint box behind it; that page draws the logo PNG as an image.
- A line that fits by a fraction of a pixel on screen can still wrap in the PDF:
  measure the natural width (a nowrap span's getBoundingClientRect) and leave a
  few px of room.
