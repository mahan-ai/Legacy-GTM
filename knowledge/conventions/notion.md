# Notion Knowledge Base Conventions

Rules for every hub page in the Nairon Notion KB (Wiki, GTM Home, team Homes). Follow these
whenever adding to the knowledge base — human or agent.

## Structure of a hub page

1. **Sections contain bullet shortcuts only.** Every item is a bulleted link:
   `- [Title](url)`. Never a raw embedded page-line inside a section.
2. **The basement holds the actual pages.** A collapsed toggle named **Pages** at the bottom
   of the hub is where pages that live on this hub physically reside (their embedded
   page-lines go inside the toggle, nowhere else).
3. **One item per page.** A page appears once as a shortcut and once in the basement —
   never two visible entries.
4. **No page icons/emojis.** The only marker allowed is a literal `🚧 ` text prefix inside
   the bullet for stub/undocumented pages: `- 🚧 [Title](url)`.
5. **Residency rule.** A shortcut on a hub points to a page that lives either in that hub's
   own basement or downstream (a team home's basement). Nothing lives "loose."

## Page types (what kind of file is this?)

- **Team** — a team's home page (GTM Home, Content Home, …)
- **Context** — settings all systems run on: mission, thesis, ICP, positioning, current niche.
  Changes only by strategic decision.
- **Systems** — how work flows (lead sourcing, sales process, delivery). Input → process →
  output, with an owner. Changes only by process redesign. **A Systems page is the story of
  how Context + Instructions + Records work together**: which Context settings it reads,
  which Instructional docs its steps use, which Record databases it reads and writes.
- **Instructional** — exact how-tos for one step. Lives nested under the system step it
  serves, never free-floating. Changes when tools change.
- **Record** — always a **database**, never a page. Continuously changing operational data:
  Business Constraints, Ideas, Objectives/Projects, call logs, pipelines. If it's a Record,
  it's a Notion database.

When listing pages in planning or on hub tables, use 3 columns: **Page | Type | Status**
(Status: Live / Exists / 🚧 Stub / Empty).

## How we plan changes to the knowledge base

The working loop (how Luka and Claude do this together):

1. **One layer at a time.** Wiki first, then a team home, then the pages inside it. Never
   restructure two levels in one pass.
2. **Plan before touching Notion.** Propose the target structure in chat as 3-column tables
   (Page | Type | Status), one table per section.
3. **Luka approves or edits the plan.** Nothing is created, moved, or deleted until he says go.
4. **Then execute in one batch** — create stubs, place shortcuts in sections, put residency
   in the basement.
5. **Brainstorm pages per section from real evidence** (systems map, constraints, call
   transcripts) — not invented filler.

## Agent safety rules (hard-won)

- Notion's API renders embedded child pages inside bullets as plain links — they are
  indistinguishable from links. **Never rewrite a hub with `replace_content`**; pages you
  can't see as embeds get silently trashed.
- Moving a page's embed between positions (e.g. into the basement) must happen **within a
  single `update_content` call** — the `<page>` tag must survive the call or the page is
  deleted.
- A markdown link does not preserve a child page. Only a `<page>` block does.
- Every page has exactly one physical home (parent). Bullets are pointers; the basement is
  residency.
