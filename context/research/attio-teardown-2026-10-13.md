# Attio teardown: how the web app is built, plus its design tokens (2026-10-13)

Why: we want an internal CRM for client leads that looks and feels like our Attio setup.
Attio can't be white-labelled or resold (terms 4.3, 4.4(b), 4.4(g)), so this file records
what it would take to build our own look-alike.

How we know (every claim carries one of these tags):
- **[live]** seen in our own workspace today, read-only, via Playwriter. Bundles, network,
  DOM, computed styles, CSS variables.
- **[public]** Attio's own words: engineering blog, job posts, docs. URL in Sources.
- **[inferred]** our reading of the evidence. Treat as likely, not proven.

Raw dump of all 2,711 CSS variables: `context/research/data/attio-tokens-raw-2026-10-13.json`.

The build lives in the `nairon-leasing` repo. Its `docs/crm/` holds this teardown split into a
brief, the stack teardown, design tokens and a drop-in `tokens.css` (committed 2026-10-13).

---

## The short version

- **The look is cheap to copy.** One font (Inter Variable), almost one text size
  (14/20, weight 500), grey neutrals, one blue accent, soft 12-colour pills, 28px controls,
  36px rows. Every token is listed below.
- **The feel comes from a custom sync engine ("Nexus").** It keeps a normalised record
  store in the browser, an IndexedDB cache, optimistic writes, batched commits and live
  updates over Ably. That is Attio's hardest piece. **Convex gives us most of it out of the box**
  (reactive queries, optimistic updates, realtime).
- **Their frontend overlaps a lot with our standard stack:** React 19, TanStack Router,
  TanStack Virtual, Radix (which shadcn is built on), dnd-kit.
- **Skip the backend.** Spanner, a Rust query engine and a bespoke graph-relational store
  exist to serve 46k+ record lists across thousands of workspaces. We don't need that scale.

---

## 1. Frontend stack

| Layer | What Attio uses | Evidence | Our standard-stack equivalent |
|---|---|---|---|
| UI library | **React 19.2.8** | [live] version string in `lib-react` bundle | React 19 |
| Language | TypeScript | [public] job posts | TypeScript |
| Bundler | **Rspack** (Rust, webpack-compatible) | [live] global `rspackChunk_attio_web_app` | Vite (via TanStack Start) |
| Router | **TanStack Router**, 548 routes | [live] `window.__TSR_ROUTER__`, routes like `/$workspaceSlug/_active/_main/companies` | TanStack Router (inside Start) |
| Headless primitives | **Radix** + **React Aria** + Floating UI | [live] `lib-radix`, `lib-react-aria`, `lib-floating` bundles; `data-radix-scroll-area-viewport` in the DOM | shadcn (= Radix + Tailwind) |
| Design system | In-house, bundle named **"picasso"** | [live] `main-picasso` bundle; [public] "our own React reconciler and component library" | shadcn |
| Styling | **StyleX** (Meta's atomic CSS) now, **vanilla-extract** for theme variables, legacy **styled-components** | [live] `x…` atomic classes and StyleX `defineVars` roots; `jtnbq6…` base-36 class/var names [inferred vanilla-extract]; `sc-…` classes still in the DOM | Tailwind CSS variables (shadcn) |
| Virtualisation | **TanStack Virtual** | [live] `useVirtualizer` / `getVirtualItems` / `measureElement` in 5 bundles | TanStack Virtual |
| Drag and drop | **dnd-kit** | [live] `lib-dnd-kit` | dnd-kit |
| Rich text + collab | **Lexical** editor + **Yjs** CRDTs | [live] `lib-lexical`, `lib-yjs`, `window.__ $YJS$ __`; [public] Lexical in job tags | skip for MVP (plain textarea) |
| Animation | **Motion** (Framer Motion) + **Rive** | [live] `lib-motion`, `lib-rive` | Motion if needed |
| Validation | **Zod** (also defines the client cache schemas) | [live] Zod schemas inside the Nexus config; [public] | Convex validators |
| Selectors | reselect + immer | [live] `__RESELECT_TOOLS__`, immer in vendors | not needed with Convex |
| Dates / i18n | dayjs, FormatJS-style i18n | [live] | date-fns or dayjs |
| Realtime transport | **Ably** (hosted pub/sub, ably-js 2.0.1); a Pusher leftover in localStorage | [live] `wss://realtime.ably.io`, channels `user:…`, `presence-collection:…` | Convex (built in) |
| Observability | OpenTelemetry to `telemetry.attio.build`, Sentry, Datadog RUM, Mixpanel session recorder, Segment, Intercom | [live] | Sentry later |
| Offline | Service worker `/assets/service-worker/sw.js` | [live] | skip |

Marketing site (attio.com) is a separate stack: Next.js + Tailwind + Motion [public].

## 2. How the table works

- **It is not a `<table>` and not a canvas.** [live] Absolutely positioned `<div>` cells inside a
  sized "scroll canvas" `<div>`, wrapped in a Radix ScrollArea.
- **It is virtualised in both directions.** [live] People has 46.5k records. The scroll area is
  1,675,840px tall (46.5k × 36px rows), yet only 270 cells are in the DOM. Each cell is
  placed with `transform: translate(x, y)`.
- **The first column is pinned** with a sticky layer (z-index 4). The header is 40px high.
- **It loads in two steps.** [live] `entity-instances/mrl` is posted with
  `{filter, sorts, initialRange:{start:0,size:1000}}`, which returns a snapshot id, a total
  count and the ordered record IDs only. Then **one request per visible column** is posted to
  `attribute-definitions/:id/values` with those IDs, which returns that column's values.
  Columns fill in independently, and sorting and filtering happen on the server.
- **Column order uses fractional keys.** [live] `sort_order: "yvi40n"` lets you drag a column
  between two others without renumbering the rest.

## 3. The data layer: "Nexus", their sync engine

[live] `window.ATTIO_NEXUS_STORE` exposes these parts:

- `_entityStore`: a normalised in-memory store of every entity (record, view, attribute).
  It has `_mutationBuffer` and `_localEntities` (optimistic, not-yet-confirmed edits) and
  `_dependedOnByEntity`.
- `_persistence`: an IndexedDB database, `attio-nexus-persistent-cache` (447 entries in ours).
  This is why the app opens instantly with data already on screen.
- `transactionService`: `_commitBatcher` (batches writes), `_entityLocker`,
  `_waitingTransactions`.
- `_lossPreventer` (`isDataLossPossible`): warns before unsaved edits are lost.
- `_referenceCounter`: drops entities no screen is using any more.
- `realtimeEvents`: Ably handlers that invalidate or refetch entities when someone else
  changes them.
- A per-entity-type config with indexes (`by_workspace`), TTLs (`timeToLiveMs`) and Zod
  persist schemas.
- Every API response carries `accurate_at` (a server timestamp), so the client knows how
  fresh each entity is.

[inferred] This is the same family as Linear's sync engine, and it is what makes Attio feel
instant. **Convex already does the core of it**: reactive queries push changes to every
open tab, optimistic updates are built in, and writes are transactions. It is missing the
IndexedDB persistence, so the first paint after a reload will be slower than Attio's. That's
fine for an internal tool.

## 4. Backend and data model

- **Database: Google Spanner.** [public] "Google's Spanner, our primary database".
- **Messaging: Google PubSub.** [public] Used to propagate formula recomputes.
- **Languages:** Node.js/TypeScript for product services, and Rust for the write path and
  the query engine. [public] "Rust-based query engine ... thousands of queries per second
  ... petabyte-scale".
- **API:** a REST-ish JSON API at `/api/common/workspaces/:slug/...`. [live] There is no
  GraphQL in the web app; the App SDK exposes a GraphQL layer for third-party apps [public].

Data model, as seen in the API [live]:

| Attio name | What it is | Key fields |
|---|---|---|
| entity-definition | an object or a list ("People", "Replied leads") | id, slug |
| attribute-definition | a column/field | `type` (text, number, select, date, timestamp, entity-reference, actor-reference), `is_multiselect`, `is_required`, `is_unique`, `is_historic`, `default_value`, `sort_order`, `ai_autofill_configuration` |
| select-option | a pill value, with its colour | per attribute |
| entity-instance | a record | id |
| value | one field value on one record | `active_from`, `active_until` (**every value keeps its history**) |
| entity-view | a saved view | |
| entity-view-attribute | a column in a view | `path`, `table_column_width`, `sort_order` |
| entity-view-sort / entity-filter-block | a view's sorts and filters | |

[inferred] Values stored with `active_from`/`active_until` give "who changed what, when" on
every field for free. That is worth copying later, because it is cheap in Convex: write a new
row instead of overwriting.

---

## 5. Design tokens

### 5.1 Typography

- **Font:** `Inter` (InterVariable.woff2, weights 100–900, plus italic), self-hosted.
  Monospace: `JetBrains Mono` (400–700).
- **Rendering:** `-webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility`.
  No OpenType features switched on.
- **Almost everything is one style.** 145 of ~170 text nodes on a list page use it:

| Use | Size / line height | Weight | Letter spacing |
|---|---|---|---|
| **Body, cells, buttons, nav, pills (default)** | **14px / 20px** | **500** | **-0.07px (-0.005em)** |
| Column header text | 14px / 20px | 500 | normal |
| Section labels ("Records", "Lists") | 12px / 16px | 500 | normal, colour = secondary |
| Workspace name | 16px / 20px | 600 | -0.16px (-0.01em) |
| Small badges | 11px / 11px | 400 | +0.22px |

The calm look comes from weight 500 and slightly tight tracking everywhere, with no bold
headings in the list view.

### 5.2 Neutrals (light → dark)

| Role | Light | Dark |
|---|---|---|
| Page background | `#ffffff` | `#101112` |
| Sidebar background | `#fbfbfb` | `#17181a` |
| Alt surface (secondary fill) | `#f6f7f7` | `#1b1c1f` |
| Text, primary | `#101112` | `#f1f2f3` |
| Text, secondary (labels) | `#000000a1` (63%) | `#ffffff99` (60%) |
| Text, muted ("Share", footer) | `#0000008c` (55%) | `#ffffff8c` |
| Text, tertiary (ghost buttons, placeholders) | `#00000080` (50%) | `#ffffff73` (45%) |
| Divider / border | `#eeeff1` | `#1b1c1f` |
| Border, stronger | `#e6e7ea` / `#d9dade` | `#212224` / `#2f3033` |
| Hover / active fill | `#0000000a` (4%) | `#ffffff0d` |
| Subtle fill (ghost button) | `#00000005` (2%) | `#ffffff08` |
| Icon grey | `#a2a4a7` / `#898a8d` | `#77797c` |

There is also a third theme, dark with a green accent (`#00d17e`). Users can set an accent
colour too (`attio:theme-accent-color`).

### 5.3 Accent and status

| Role | Value |
|---|---|
| Primary (fills, buttons) | `#266df0`, hover `#215bc4` |
| Primary on dark (text/links) | `#4e8cfc` |
| Primary tints | `#266df01a` (10%), `#266df00d` (5%), `#266df033` (20%), `#266df066` focus ring |
| Danger | `#ff5454`, hover `#eb3b3b`, text `#ba2525` |
| Success | `#02ad6e`, text `#007d53` |
| Warning | `#cf8300`, text `#874d00` |

### 5.4 Pill palette (select options, status, tags)

Recipe for every pill: soft background + dark text + 1px **inset** ring
(`box-shadow: inset 0 0 0 1px <ring>`), radius 7px, padding 0 4px, height 22px, text 14/20
weight 500. Measured on our "Intent", "Chase status" and "Lane" columns.

| Hue | Background | Ring | Text | Solid (dots, charts) |
|---|---|---|---|---|
| Grey | `#f6f7f7` | `#eeeff1` | `#505155` | `#a2a4a7` |
| Blue | `#e5eeff` | `#d6e5ff` | `#215bc4` | `#266df0` |
| Cyan | `#ddf7ff` | `#d0eff7` | `#056c87` | `#00b9eb` |
| Green | `#e0fced` | `#cbf7e1` | `#007d53` | `#00d17e` |
| Lime | `#f4fbcb` | `#e9f797` | `#536300` | `#aabf2a` |
| Yellow | `#fdf7c4` | `#fcef7e` | `#665a00` | `#cfb700` |
| Amber | `#fff3cc` | `#ffe59e` | `#874d00` | `#f5a300` |
| Orange | `#feeee1` | `#fee0c8` | `#9e3f00` | `#f97514` |
| Red | `#ffebeb` | `#ffdcdb` | `#ba2525` | `#ff5454` |
| Pink | `#feecf3` | `#fdddea` | `#b81c5d` | `#fa4b94` |
| Magenta | `#fdedff` | `#fad6ff` | `#9c1bab` | `#db4beb` |
| Purple | `#f5f0ff` | `#e8ddfe` | `#6238b5` | `#9b69ff` |

Dark theme pills use deep backgrounds with light text, e.g. green `#1d4034` / `#a7f2cf` and
red `#4e1b28` / `#ffd1d1`. The full set is in the raw JSON (selector `.jtnbq65v`).

### 5.5 Elevation (shadows)

Attio uses layered, blue-tinted shadows (`#1c2840`) instead of borders on controls.

| Level | Used on | Value |
|---|---|---|
| e1 | buttons, inputs, search | `inset 0 0 0 1px #0000, 0 0 2px 0 #1c28402e, 0 1px 3px 0 #0000000a` |
| e2 | menus, popovers | `inset 0 0 0 1px #0000, 0 0 0 1px #1c28400a, 0 4px 8px -4px #1c28401f, 0 4px 12px -2px #18294b29` |
| e3 | modals, dialogs | `0 8px 28px -6px #1c28401f, 0 18px 88px -4px #1c284029, 0 0 1px 0 #1c284029` |
| Primary button | "Add Person" | `inset 0 0 0 1px #0000000f, 0 2px 4px -2px #266df01f, 0 3px 6px -2px #266df014` |

### 5.6 Spacing, radius, sizes

- **Spacing scale** (StyleX vars): 0, 1, 2, 4, 6, 8, 10, 12, 16, 20, 24, 28, 32, 36, 40, 48, 56,
  64, 72, 96, 128px. The gaps actually used most are 4, 6, 8, 3 and 2.
- **Radius scale:** 0, 2, 4, 6, 8, 9, 10, 12, 14, 16, 20, 24, 32px.
  In use: pills 7, buttons 8, nav items 9, menu rows 6, avatars 50%, small icons 3.
- **Icons:** 16px, almost all of them.

### 5.7 Component specs (measured)

| Component | Spec |
|---|---|
| Sidebar | 275px wide, bg `#fbfbfb`, 1px right border `#eeeff1`, inner padding 0 8px |
| Workspace header | 48px high, bottom divider as `box-shadow: 0 1px 0 #eeeff1` |
| Nav item | 28px high, padding 0 4px 0 8px, gap 6px, radius 9px, 16px icon. Active: bg `#0000000a` |
| Section label row | 28px, padding 4px 4px 4px 8px, text 12/16 secondary |
| Page header bar | 48–49px, padding 0 12px, bottom border `#eeeff1` |
| Toolbar row (views, sort, filter) | 48px, padding 0 12px, gap 12px |
| Button, secondary | 28px high, padding 4px 6px, radius 8px, bg `#fff`, shadow e1, gap 6px |
| Button, primary | 28px, padding 4px 8px 4px 6px, radius 8px, bg `#266df0`, white text, primary shadow |
| Button, ghost ("Sort", "Filter") | 28px, padding 0 8px, radius 8px, bg `#00000005`, text 50% black |
| Search field | 28px, radius 8px, bg `#fff`, shadow e1 |
| Table header cell | 40px, padding 0 12px, bottom border `#eeeff1`, bg `#fff`, 16px type icon before the label |
| Table body row | 36px (35px cell + 1px divider), cell padding 8px 12px 0 |
| First (name) column | 250px, pinned, padding 0 8px 0 16px, avatar + name link |
| Footer ("count", "Add calculation") | 37px, padding 0 12px, borders `#eeeff1`, muted text |
| Pill | 22px, radius 7px, padding 0 4px, inset ring (see 5.4) |

### 5.8 Drop-in for shadcn (our stack)

shadcn reads these CSS variables. With these values our components start out looking like
Attio [inferred mapping]:

```css
:root {
  --background: #ffffff;  --foreground: #101112;
  --sidebar: #fbfbfb;     --sidebar-foreground: #101112;
  --muted: #f6f7f7;       --muted-foreground: #000000a1;
  --accent: #0000000a;    --accent-foreground: #101112;   /* hover/active fill */
  --primary: #266df0;     --primary-foreground: #ffffff;
  --destructive: #eb3b3b;
  --border: #eeeff1;      --input: #e6e7ea;   --ring: #266df066;
  --radius: 8px;
  --shadow-e1: inset 0 0 0 1px #0000, 0 0 2px 0 #1c28402e, 0 1px 3px 0 #0000000a;
  --shadow-e2: inset 0 0 0 1px #0000, 0 0 0 1px #1c28400a, 0 4px 8px -4px #1c28401f, 0 4px 12px -2px #18294b29;
  --shadow-e3: 0 8px 28px -6px #1c28401f, 0 18px 88px -4px #1c284029, 0 0 1px 0 #1c284029;
  --font-sans: "Inter", sans-serif;  --font-mono: "JetBrains Mono", monospace;
}
.dark {
  --background: #101112;  --foreground: #f1f2f3;
  --sidebar: #17181a;     --muted: #1b1c1f;  --muted-foreground: #ffffff99;
  --accent: #ffffff0d;    --primary: #266df0;
  --border: #1b1c1f;      --input: #212224;
}
body { font: 500 14px/20px var(--font-sans); letter-spacing: -0.005em;
       -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility; }
```

---

## 6. What this means for our build

**Copy (cheap, high impact):**
- All of section 5: Inter at 14/20 weight 500, the neutrals, the 12-hue pill recipe, the
  e1–e3 shadows, 28px controls, 36px rows, the 275px sidebar.
- The table pattern: TanStack Virtual in both directions, a pinned first column, absolutely
  positioned cells. tablecn (MIT, TanStack Table + shadcn) or gridcn (licence not checked)
  already give us most of this on shadcn.
- The data model's shape: objects → attributes (typed, with select options) → records →
  values; views → columns (width + fractional order) → sorts → filters.

**Get from Convex instead of building:**
- Realtime, optimistic updates and transactional writes. This replaces Nexus + Ably + REST,
  the hardest thing Attio built.

**Skip for the MVP:**
- StyleX / vanilla-extract (Tailwind via shadcn does the job), Lexical + Yjs collaborative
  notes, Rust, Spanner, column-by-column loading (only needed past ~10k rows per view), the
  IndexedDB cache, the service worker.

**Worth adding later:**
- Value history (`active_from`/`active_until`) for "who changed this, when".

---

## Sources

Live inspection (2026-10-13, our workspace `nairon-ai`, read-only): bundle list and versions,
globals, network log (REST + Ably websocket), DOM structure of the list view and the 46.5k
People view, computed styles of ~30 components, 276 CSS rules with 2,711 variables.

Public:
1. attio.com/legal/terms-and-conditions (4.3, 4.4(b), 4.4(g), 18.4): no resale or sublicensing
2. attio.com/blog/we-held-our-first-hackathon (2025-09-08): own React reconciler and component library
3. attio.com/engineering/blog/how-we-built-formula-attributes (2026-07-30): Spanner, PubSub, Rust write path, Lezer
4. attio.com/engineering/blog/where-s-the-technical-challenge-in-crm-anyway- (2025-11-14): Rust query engine, 250k events/min
5. attio.com/engineering/blog/javascript-string-slice-considered-harmful (2025-06-16): Spanner over gRPC
6. attio.com/engineering/blog/introducing-universal-context (2026-02-04): "Particle" graph-relational model
7. attio.com/engineering/blog/react-data-list-building-virtualized-uis-declaratively (2025-09-10); github.com/attio/react-data-list
8. attio.com/engineering/blog/ask-attio-a-technical-look-at-our-new-agent (2026-03-11): Zod component schemas
9. jobs.ashbyhq.com/attio/70c55694-4f19-4077-b7fc-aa130048af62 (2026-05-28): "Node.js backend and React frontend"
10. docs.attio.com/sdk/overview, /sdk/components/*: App SDK primitives (Card, Stack, Grid, Badge, token spacing)
