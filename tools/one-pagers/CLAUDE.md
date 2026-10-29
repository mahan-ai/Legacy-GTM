# tools/one-pagers/ — one-page PDFs for prospects

One HTML page per one-pager, printed to an A4 PDF by headless Chrome. The
dark header art is the website's voice-agent sphere drawn as a planet
(`hero.html` + `sphere.js`, the same engine as the `nairon-statics` skill);
every word stays real text in the PDF, so links click.

| Page | For | Variants |
|---|---|---|
| `podcast-guest.html` | People who reply yes to a podcast invite | `?v=a` we + family portfolio, `?v=b` we, no family, `?v=c` third person, `?v=d` About Nairon in three paragraphs, Mahan's draft (About block only; d also gets a taller stage) |

## Commands

    tools/one-pagers/build.sh podcast-guest a b c d # -> out/podcast-guest-{a,b,c,d}.pdf
    tools/one-pagers/build.sh podcast-guest         # -> out/podcast-guest.pdf (variant a)

Needs Google Chrome in `/Applications` and python3. Each PDF line must say
`1 page`; more means the page overflows. Rasterize to look at it:
`sips -s format png -Z 1300 out/<file>.pdf --out <png>`.

## Files

- `<page>.html`: the page. `<meta name="stage">` holds the header art query
  (band `w`/`h`, planet `cx`/`top`/`d`, scrim `sw`/`sx`/`sy`); `build.sh`
  draws it to `img/stage-<page>.png`, which the page uses as its background.
- `hero.html`, `sphere.js`: the header art. `img/`: Geist woff2, the logo
  PNG (used as a CSS mask, the period drawn in blue), host photos.
- `out/`: the built PDFs, committed so anyone can pull and send them.

## Rules

- A4 is 794 x 1122 CSS px with `@page { size: A4; margin: 0; }`; the page
  must stay one page.
- Brand: Geist only, sentence case, no grey text, no em dashes.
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
