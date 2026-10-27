"""
R5 · the listing researcher (context/process/16-research-driven-allocation.md).

Finds one live listing per account and how long it has been listed, so the
planner can pick the sales email: listing with days -> slow-listing copy,
listing without days -> name-drop copy, no own listing -> content.

Model tail, like the hook pipeline: Python never calls a model or the
network. Two steps:

    python3 -m tools.research listings prepare --accounts FILE --label L
        one run dir (state.py), one prompt per batch of up to 5 accounts at
        prompts/listings-NN.md, each naming its response path
        responses/listings-NN.json. A Claude Code subagent does the research
        (Exa) and writes that file.
    python3 -m tools.research listings ingest RESPONSES... --run RUN_ID
        validates the responses, applies the downgrade rules, writes the R1
        facts file runs/<run_id>-facts.json and the run report
        runs/<date>-<label>-listings-ingest.json.

Accounts file: a CSV (record_id, company_domain, name), the planner's plan
JSON ({"accounts": [{record_id, name, domain}]}), or the planner's
facts-needed JSON ([{account_id, domain, names: [...]}]). A facts-needed row
whose names hold none of ACCOUNT_FACT_NAMES is never prompted
(listings:not_needed) but still counted.

Ledger (stage `listings`, one row per account): passed = the account got a
listing_category fact (with_days, no_days and none all pass). The ingest
report is the batch's full account: prepare-time stops are carried into it
with their original code.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import date

from ..ingest.report import now_iso, write_report
from .facts import ACCOUNT_FACT_NAMES, expires_for, parse_date, validate_fact, write_facts
from .reasons import ledger as new_ledger
from .state import RunDir, find_run, open_run, slug

STAGE = 'listings'
CATEGORIES = ('with_days', 'no_days', 'none')
LISTING_MODELS = ('per-address', 'apartment-community', 'mixed', 'none-found')
DAYS_SIGNALS = ('zillow_listed_for_rent', 'mls_list_date', 'zumper_days_on_market',
                'hotpads_listed_date', 'other')
# The default window, used when no Live listing hook sets one (F9.4): a
# with_days listing is MIN_DAYS up to MAX_DAYS - 1 days old. A listing up
# MAX_DAYS or more may be abandoned or unleasable: never used, not even by
# name (Luka, 2026-10-06); decide() drops any claim that old to none.
# `window()` replaces both with the union of the Live listing hooks'
# `listing_days` (outreach copy sheet, 2026-10-26), and the prompt, the
# _METHOD text and decide() all follow it.
MIN_DAYS = 30
MAX_DAYS = 70
DEFAULT_BATCH_SIZE = 5
# Research budget per firm, written into every prompt; .cursor/agents/batch-listings.md
# says the same (test LST-2 holds them together). Cursor cost research 2026-10-24:
# a listings job's tokens are the page text in its context, re-read on every tool
# call, so the cut is on text, not on calls (Luka 2026-10-24: never fewer searches
# than the jobs use). Measured: the rounds' logged subagent Exa calls were 1.8-8.7
# per listings firm (median 3.9, identify/openers included, so an upper bound);
# EXA_BUDGET sits above the highest. PAGE_CHARS: Zillow's "Listed for rent" row
# sat at ~4,500-5,500 characters of Exa's page text in a 2026-10-24 check, so
# 6,000 per URL keeps the listing and the date. Off switch for the text rules:
# LISTINGS_LEAN=0 (the prompt as of 2026-10-23).
EXA_BUDGET = int(os.environ.get('LISTINGS_EXA_BUDGET') or 12)
PAGE_CHARS = int(os.environ.get('LISTINGS_PAGE_CHARS') or 6000)
LEAN = os.environ.get('LISTINGS_LEAN', '1') != '0'


# ------------------------------------------------------------------ input

def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ''


def norm_domain(v) -> str:
    d = _text(v).lower()
    d = re.sub(r'^https?://', '', d)
    d = re.sub(r'^www\.', '', d)
    return d.split('/')[0]


def _row(item: dict) -> dict:
    names = item.get('names')
    return {
        'account_id': _text(item.get('account_id') or item.get('record_id')),
        'domain': norm_domain(item.get('domain') or item.get('company_domain')),
        'name': _text(item.get('name') or item.get('company_name')),
        # None = no facts-needed list (CSV / plan JSON): every listing fact is wanted.
        'names': list(names) if isinstance(names, list) else None,
    }


def load_accounts(path: str) -> list[dict]:
    """CSV, plan JSON or facts-needed JSON -> [{account_id, domain, name, names}]."""
    with open(path, newline='') as f:
        text = f.read()
    head = text.lstrip()[:1]
    if head in ('[', '{'):
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get('accounts'), list):
            data = data['accounts']
        if not isinstance(data, list):
            raise ValueError(f'{path}: expected a JSON list, or an object with an "accounts" list')
        return [_row(x if isinstance(x, dict) else {}) for x in data]
    return [_row(r) for r in csv.DictReader(io.StringIO(text))]


# ----------------------------------------------------------------- prompt

_SCHEMA = """{
  "batch": __BATCH__,
  "accounts": [
    {
      "account_id": "copied exactly from the list above",
      "domain": "firm.com",
      "name": "the firm's name as its own site gives it",
      "listing_model": "per-address | apartment-community | mixed | none-found",
      "live_listings": 0,
      "feed_url": "https://... the firm's own live feed you checked, or empty",
      "category": "with_days | no_days | none",
      "listing": {
        "name": "1420 Maple Ave",
        "address_full": "1420 Maple Ave, Austin, TX 78704",
        "days": 75,
        "days_signal": "zillow_listed_for_rent | mls_list_date | zumper_days_on_market | hotpads_listed_date | other",
        "listed_date": "YYYY-MM-DD or null",
        "source_url": "https://...",
        "residential": true,
        "still_live_on_feed": true,
        "attribution": "how you know this is the firm's listing"
      },
      "evidence": "one or two sentences a reviewer can check",
      "unknowns": "what you could not verify"
    }
  ]
}"""

_METHOD = """## Rules

- Every number needs a source URL. Never invent a number. Do not speculate: what you cannot verify goes in "unknowns".
- Load Exa first: ToolSearch query "select:mcp__claude_ai_Exa__web_fetch_exa,mcp__claude_ai_Exa__web_search_exa" (fallback "select:mcp__exa__web_fetch_exa,mcp__exa__web_search_exa"). Zillow blocks curl; Exa fetch works. curl works for AppFolio listing pages.
- Budget: at most __EXA__ Exa calls per firm (a fetch of several Zillow URLs at once counts as one). If a firm needs more, record what you have and move on.
__LEAN__- Read-only: do not edit any repo file, do not contact anyone, do not spawn subagents.

## Method, per firm

1. **Find the firm's own live feed.** `<sub>.appfolio.com/listings` (curl works; listings are `listing-item` blocks), Buildium, Rent Manager, Rentvine, ShowMojo, Tenant Turner, nesthub, or the firm's own "available rentals" page. Watch for name collisions: a same-named firm in another state is not this firm (check domain, city, phone).
2. **Classify `listing_model`.** `per-address`: one address or unit at a time, like a single-family manager. `apartment-community`: whole communities through community sites / RentCafe / Entrata / RealPage; units only on building pages. `mixed`: both. `none-found`: no public listings (say what you checked).
3. **Per-address (and the per-address part of mixed): days on market.** Check up to 12 of the oldest-looking listings (earliest available date, price drops, move-in specials) on Zillow: `https://www.zillow.com/homes/<street>-<city>,-<ST>-<zip>_rb/` via Exa fetch, batches of 6-8 URLs, maxCharacters ~6000. ALWAYS put the ZIP in the URL and check the page's city matches (Zillow often resolves to the wrong city). Days = today minus the LATEST "Listed for rent" row in Price history. NEVER use the "days on Zillow" counter (it resets on relists). Max 2 URL attempts per address (second try: change the APT/Unit part, St vs Street, spelling).
4. **No Zillow rental page:** try, in order, MLS mirrors (Coldwell Banker, eXp, Windermere, Redfin, Realtor.com: "List Date"), Zumper ("Days on market: N"), HotPads ("Listed <date>": it prints no year, say so in evidence). Cached pages carry stale counters: prefer a dated list date and compute the days yourself.
5. **Attribution.** The listing names the firm, or matches its feed (address, rent, description template). If not, exclude it.
6. **Pick the oldest attributable live listing that has been up UNDER __MAX__ days** and confirm it is still on the firm's own feed today. A listing up __MAX__+ days may be abandoned or unleasable: never pick it, not even by name. Then the category:
   - `with_days`: that listing has an explicit days signal from step 3 or 4 of __MIN__ to __HI__ days, with the source URL that shows it.
   - `no_days`: a live listing of their own but no explicit days number (an undated live listing is fine), OR the firm is an apartment-community operator (no per-unit days exist there).
   - `none`: nothing live of their own (subsidized waitlists, home builders, a feed of other brokers' listings, only office/retail/commercial space, nothing found), OR every live listing you could date is __MAX__+ days and no other listing of theirs is live.

## How to write `listing.name`

It goes into an email as written: "<name> is still on the market." The most specific open thing:
- a home: the street address only, e.g. "1420 Maple Ave" (city, state and ZIP go in `address_full`);
- an apartment community: the unit or floor plan at the community, e.g. "the 2-bed at Hillcrest Apartments", else the community name.

## Field rules

- `days`: an integer (today minus `listed_date` when you have the date); null when there is no explicit days number.
- `days_signal`: where the days came from, one of the five values; null when there are no days.
- `listed_date`: YYYY-MM-DD of the latest listed date, or null (Zumper gives only a count).
- `source_url`: the page that shows the days (with_days) or the listing (no_days).
- `residential`: required, true or false. True only for a home or apartment people rent to live in; false for office, retail, medical, industrial or any other commercial space. A listing that is not residential is never used: pick a residential one, else `none`.
- `still_live_on_feed`: true if you saw it on the firm's feed today, false if it is gone, null if you could not check. An address listing with no `listed_date` is only used when this is true.
- `attribution`: how you know it is the firm's listing. Leave it empty if you could not attribute it.
- `category` `none`: `listing` may be null."""


_LEAN_RULES = """- Page text (it stays in your context for every later call, so keep it small; never fewer calls than the work needs):
  - Search first and read the highlights: a search result that already shows the date (Zumper "Days on market", HotPads "Listed <date>", an MLS "List Date") needs no fetch.
  - Fetch only the pages that carry the listing or its date: the firm's listing feed (when curl cannot read it) and the listing pages. Never a home page, an about page or a whole site: search for the feed instead.
  - maxCharacters at most __CHARS__ per URL on every fetch (Zillow's price history sits inside the first 6000).
  - Never fetch the same URL twice: what you fetched is already in your context.
"""


def method_text(exa: int | None = None, lean: bool | None = None, chars: int | None = None,
                *, min_days: int = MIN_DAYS, max_days: int = MAX_DAYS) -> str:
    """The rules + method with this run's budget and window in them
    (`max_days` is exclusive: the defaults print today's text byte for byte)."""
    lean = LEAN if lean is None else lean
    rules = _LEAN_RULES.replace('__CHARS__', str(PAGE_CHARS if chars is None else chars)) if lean else ''
    return (_METHOD.replace('__EXA__', str(EXA_BUDGET if exa is None else exa))
            .replace('__LEAN__', rules)
            .replace('__MAX__', str(max_days)).replace('__MIN__', str(min_days))
            .replace('__HI__', str(max_days - 1)))


def window(config_path: str | None = None) -> tuple[int, int, str]:
    """(min days, max days exclusive, where it came from). The union of every
    Live listing hook's `listing_days` in the outreach copy config (F9.4):
    hooks at 30 to 60 and 50 to 90 give 30 to 90, so (30, 91). No Live listing hook,
    or no readable config, keeps the default (MIN_DAYS, MAX_DAYS), so the
    prompt is today's byte for byte. Never raises: research never refuses on
    the config."""
    from ..ingest import outreach_copy as oc
    try:
        cfg = oc.load(config_path)
    except Exception as e:  # noqa: BLE001 - config:missing / invalid / tampered: keep the default
        return MIN_DAYS, MAX_DAYS, f'default ({getattr(e, "code", type(e).__name__)})'
    spans = [tuple(h.criteria['listing_days']) for h in cfg.hooks.values()
             if h.live and h.signal == 'listing' and 'listing_days' in (h.criteria or {})]
    if not spans:
        return MIN_DAYS, MAX_DAYS, f'default (no Live listing hook in {cfg.version})'
    lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
    return lo, hi + 1, f'{cfg.version} Live listing hooks {sorted(spans)}'


def _account_line(i: int, acc: dict) -> str:
    name = acc['name'] or '(not given: find it from the domain)'
    domain = acc['domain'] or '(not given: find it from the name)'
    return f"{i}. account_id: `{acc['account_id']}` · domain: `{domain}` · name: {name}"


def build_prompt(run: RunDir, n: int, total: int, batch: list[dict], today: str,
                 min_days: int = MIN_DAYS, max_days: int = MAX_DAYS) -> str:
    parts = [
        f"# Listing research · batch {n} of {total} · run {run.run_id}",
        "",
        f"Today is {today}. Research the {len(batch)} property-management firm(s) below "
        "and write ONE JSON file. For each firm: find its oldest live listing of its own "
        f"that has been up under {max_days} days, and how many days it has been listed.",
        "",
        method_text(min_days=min_days, max_days=max_days),
        "",
        "## The firms",
        "",
    ]
    parts += [_account_line(i, acc) for i, acc in enumerate(batch, start=1)]
    parts += [
        "",
        f"This batch has {len(batch)} firm(s); your accounts array must have exactly "
        f"{len(batch)} entries, one per account_id above, account_id copied exactly.",
        "",
        "## Response",
        "",
        "Write one JSON object (no wrapping list, no comments) matching this shape:",
        "",
        "```json",
        _SCHEMA.replace('__BATCH__', str(n)),
        "```",
        "",
        f"Write the JSON to: {run.response_path(STAGE, n)}",
        "Write that JSON file and nothing else.",
        "",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------- prepare

def _run_label(run: RunDir) -> str:
    # run_id minus its YYYY-MM-DD- prefix, so a -2 collision suffix is kept.
    return run.run_id[11:] if len(run.run_id) > 11 else run.run_id


def facts_path(run: RunDir) -> str:
    return os.path.join(os.path.dirname(run.root), f'{run.run_id}-facts.json')


def prepare(accounts, label: str | None = None, today: str | None = None, *,
            root: str | None = None, batch_size: int = DEFAULT_BATCH_SIZE,
            config_path: str | None = None) -> dict:
    """Accounts file (path) or already-parsed rows -> a fresh run with one
    prompt per batch of `batch_size`. No network. The days window comes from
    the outreach copy config (`window`, F9.4) and is kept in state.json, so
    ingest judges with the window the prompt asked for. Returns
    {run, prompts, report_path, report, ledger}."""
    started = now_iso()
    min_days, max_days, window_source = window(config_path)
    today = parse_date(today or started[:10], 'today').isoformat()
    if isinstance(accounts, str):
        source = accounts
        rows = load_accounts(accounts)
        label = label or slug(os.path.splitext(os.path.basename(accounts))[0])
    else:
        source = '(in-memory rows)'
        rows = [_row(r) for r in accounts]
    label = label or 'listings'

    lg = new_ledger()
    stage = lg.stage(STAGE)
    run = open_run(label, root=root, resume=False)

    seen: set[str] = set()
    picked: list[dict] = []
    skipped: list[dict] = []

    def skip(lid: str, reason: str, detail: str) -> None:
        stage.stop(lid, reason, detail)
        skipped.append({'id': lid, 'reason': reason, 'detail': detail})

    for n, row in enumerate(rows, start=1):
        aid = row['account_id']
        where = f"row {n} ({row['domain'] or row['name'] or 'blank'})"
        if not aid:
            lid = f'row-{n}'
            stage.arrive(lid)
            skip(lid, 'listings:bad_input', f'{where}: no account id')
            continue
        if aid in seen:
            lid = f'{aid}@row-{n}'
            stage.arrive(lid)
            skip(lid, 'listings:duplicate', f'{where}: account id already listed')
            continue
        seen.add(aid)
        stage.arrive(aid)
        if not row['domain'] and not row['name']:
            skip(aid, 'listings:bad_input', f'{where}: neither domain nor name')
        elif row['names'] is not None and not set(row['names']) & set(ACCOUNT_FACT_NAMES):
            skip(aid, 'listings:not_needed', f"{where}: needs {row['names']}, no listing fact")
        else:
            picked.append(row)

    batches = [picked[i:i + batch_size] for i in range(0, len(picked), batch_size)]
    prompts: list[str] = []
    for n, batch in enumerate(batches, start=1):
        path = run.prompt_path(STAGE, n)
        with open(path, 'w') as f:
            f.write(build_prompt(run, n, len(batches), batch, today, min_days, max_days))
        prompts.append(path)
        for acc in batch:
            stage.pass_on(acc['account_id'])

    state = {
        'kind': 'listings',
        'run_id': run.run_id,
        'label': label,
        'started': started,
        'today': today,
        'source': source,
        'accounts': {a['account_id']: a for a in picked},
        'batches': {STAGE: [[a['account_id'] for a in b] for b in batches]},
        'skipped': skipped,
        'window': {'min_days': min_days, 'max_days': max_days, 'source': window_source},
    }
    run.save(state)

    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-listings-prepare', ledger=lg,
        started=started, ended=now_iso(), applied=None,
        extra={'run_id': run.run_id, 'today': today, 'source': source, 'prompts': prompts,
               'window': state['window']},
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'prompts': prompts, 'report_path': report_path,
            'report': report, 'ledger': lg, 'window': state['window']}


def window_line(win: dict) -> str:
    """The days window as the CLI prints it. A default that came from an
    unreadable (missing, stale, tampered) config is a WARNING, so nobody
    researches the wrong window without seeing it."""
    src = str(win.get('source', ''))
    line = f"window {win.get('min_days')} to {int(win.get('max_days', 0)) - 1} days ({src})"
    if src.startswith('default (') and not src.startswith('default (no Live listing hook'):
        line = 'WARNING: outreach copy config not readable, default ' + line
    return line


# ------------------------------------------------------------------ rules

def _url(v) -> str:
    """First token if it is an http(s) URL, else '' (a model sometimes
    appends a note after the URL)."""
    s = _text(v)
    tok = s.split()[0] if s else ''
    return tok if tok.startswith(('http://', 'https://')) else ''


def _int_like(v):
    """int / digit string -> int; None -> None; anything else -> ValueError."""
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        raise ValueError(f'not an integer: {v!r}')
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    raise ValueError(f'not an integer: {v!r}')


def _leading_date(v) -> date | None:
    m = re.match(r'\s*(\d{4}-\d{2}-\d{2})', v) if isinstance(v, str) else None
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def shape_error(obj) -> str | None:
    """The reason an account object is unusable, or None. Only what the rules
    cannot work around is an error; weak evidence is a downgrade, not this."""
    if not isinstance(obj, dict):
        return f'account entry is {type(obj).__name__}, not an object'
    cat = obj.get('category')
    if cat not in CATEGORIES:
        return f'category {cat!r} is not one of {list(CATEGORIES)}'
    listing = obj.get('listing')
    if cat != 'none' and not isinstance(listing, dict):
        return f'category {cat} needs a listing object, got {type(listing).__name__}'
    if isinstance(listing, dict):
        try:
            days = _int_like(listing.get('days'))
        except ValueError as e:
            return f'listing.days {e}'
        if days is not None and days < 0:
            return f'listing.days is negative ({days})'
        if listing.get('name') is not None and not isinstance(listing.get('name'), str):
            return 'listing.name is not a string'
    elif listing is not None:
        return f'listing must be an object or null, got {type(listing).__name__}'
    return None


def _age(listing: dict, today: date) -> int | None:
    """How long the listing has been up: today minus listed_date when that is
    a date not after today, else the model's days number, else None."""
    listed = _leading_date(listing.get('listed_date'))
    if listed is not None and listed <= today:
        return (today - listed).days
    return _int_like(listing.get('days'))


def _days(listing: dict, today: date, model,
          min_days: int = MIN_DAYS) -> tuple[int | None, list[str], str]:
    """(days, why with_days is unsupported, recompute note)."""
    why: list[str] = []
    note = ''
    days = _int_like(listing.get('days'))
    listed = _leading_date(listing.get('listed_date'))
    if listed is not None:
        if listed > today:
            why.append(f'listed_date {listed} is after today')
            days = None
        else:
            computed = (today - listed).days
            if days is not None and abs(days - computed) > 1:
                note = f'model said {days}, {today} minus {listed} is {computed}'
            days = computed
    signal = listing.get('days_signal')
    if signal not in DAYS_SIGNALS:
        why.append('no days_signal' if not signal else f'unknown days_signal {signal!r}')
    if days is None:
        why.append('no days number')
    elif days < min_days:
        why.append(f'{days} days is under {min_days}')
    if not _url(listing.get('source_url')):
        why.append('no source_url for the days')
    if model == 'apartment-community':
        why.append('apartment-community operator: no per-unit days')
    return days, why, note


def decide(obj: dict, *, today: str, account_id: str, domain: str,
           min_days: int = MIN_DAYS, max_days: int = MAX_DAYS) -> dict:
    """One valid account object -> {category, claimed, flags, facts}. Pure.
    `min_days` / `max_days` (exclusive) are the run's window (`window`).

    Order: age (max_days+ -> none, any claim) -> residential (not true ->
    none) -> days check (with_days only) -> attribution -> still live (false
    -> none; an address listing with no listed_date needs true) -> a name ->
    a source for the name. Each failure lowers the category and leaves a
    flag; nothing here stops the account."""
    day = parse_date(today, 'today')
    claimed = obj['category']
    cat = claimed
    flags: list[tuple[str, str]] = []
    lst = obj.get('listing') if isinstance(obj.get('listing'), dict) else {}
    model = obj.get('listing_model')
    name = _text(lst.get('name'))
    listing_url = _url(lst.get('source_url'))
    name_url = listing_url or _url(obj.get('feed_url'))
    days, signal, note = None, lst.get('days_signal'), ''

    # The researcher can ignore the prompt's window: a listing this old is
    # never used, with days or by name.
    age = _age(lst, day)
    if cat != 'none' and age is not None and age >= max_days:
        flags.append(('listings:too_old',
                      f'{age} days is {max_days} or more: may be abandoned, never used'))
        cat = 'none'
    # A commercial listing (office, retail) never goes in a leasing email;
    # one the researcher did not say is residential counts the same.
    residential = lst.get('residential')
    if cat != 'none' and residential is not True:
        flags.append(('listings:not_residential',
                      'listing is commercial, not residential' if residential is False
                      else f'residential is {residential!r}, not true'))
        cat = 'none'
    if cat == 'with_days':
        days, why, note = _days(lst, day, model, min_days)
        if why:
            flags.append(('listings:unsupported_days', '; '.join(why)))
            cat = 'no_days'
    if cat != 'none' and not _text(lst.get('attribution')):
        cat = 'no_days' if name else 'none'
        flags.append(('listings:unattributed', f'no attribution; now {cat}'))
    if cat != 'none' and lst.get('still_live_on_feed') is False:
        flags.append(('listings:not_live', 'listing no longer on the firm feed'))
        cat = 'none'
    elif (cat != 'none' and model != 'apartment-community'
          and _leading_date(lst.get('listed_date')) is None
          and lst.get('still_live_on_feed') is not True):
        # No date to bound its age: only a listing seen on the feed today is used.
        flags.append(('listings:live_unknown',
                      'undated address listing not confirmed on the firm feed today'))
        cat = 'none'
    if cat != 'none' and not name:
        flags.append(('listings:no_name', 'no listing.name'))
        cat = 'none'
    if cat != 'none' and not name_url:
        flags.append(('listings:no_source', 'neither listing.source_url nor feed_url'))
        cat = 'none'
    if cat == 'with_days' and note:
        flags.append(('listings:days_recomputed', note))

    found_at = day.isoformat()
    base = {'scope': 'account', 'account_id': account_id, 'domain': domain,
            'found_at': found_at, 'expires_at': expires_for(found_at)}
    cat_evidence = f"listing_model {model or '?'}; {_text(obj.get('evidence'))}".strip()
    if cat != claimed:
        cat_evidence += f" [researcher said {claimed}; {'; '.join(d for _, d in flags)}]"
    facts = [{**base, 'name': 'listing_category', 'value': cat, 'source_url': '',
              'evidence': cat_evidence}]
    if cat in ('with_days', 'no_days'):
        live = ' Still on the firm feed today.' if lst.get('still_live_on_feed') is True else ''
        facts.append({**base, 'name': 'listing_name', 'value': name, 'source_url': name_url,
                      'evidence': (_text(lst.get('attribution')) + live).strip()})
    if cat == 'with_days':
        listed = _leading_date(lst.get('listed_date'))
        how = (f'{found_at} minus listed {listed}' if listed else 'day count read off the page')
        facts.append({**base, 'name': 'listing_days', 'value': str(days),
                      'source_url': listing_url, 'evidence': f'{signal}; {how}'})
    return {'category': cat, 'claimed': claimed, 'flags': flags, 'facts': facts}


# ----------------------------------------------------------------- ingest

_SUFFIX_RE = re.compile(r'-(\d+)\.json$')


def _collect(paths: list[str]) -> tuple[dict, dict, list[str], int]:
    """-> (account_id -> [objects], bad batch n -> error, file errors, objects without an id)."""
    by_id: dict[str, list] = {}
    bad_batches: dict[int, str] = {}
    errors: list[str] = []
    no_id = 0
    for path in dict.fromkeys(os.path.abspath(p) for p in paths):
        m = _SUFFIX_RE.search(os.path.basename(path))
        n = int(m.group(1)) if m else None
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            err = f'{os.path.basename(path)}: unreadable ({e})'
        else:
            if isinstance(data, dict) and isinstance(data.get('accounts'), list):
                for obj in data['accounts']:
                    aid = _text(obj.get('account_id')) if isinstance(obj, dict) else ''
                    if aid:
                        by_id.setdefault(aid, []).append(obj)
                    else:
                        no_id += 1
                continue
            err = f'{os.path.basename(path)}: not an object with an "accounts" list'
            if isinstance(data, dict) and isinstance(data.get('batch'), int):
                n = data['batch']
        errors.append(err)
        if n is not None:
            bad_batches[n] = err
    return by_id, bad_batches, errors, no_id


def ingest(run, responses: list[str], *, root: str | None = None) -> dict:
    """Response files -> R1 facts file + run report. Never raises on bad
    responses (they are ledger stops); a crash is recorded in the report.
    Returns {run, facts_path, facts, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    state = run.load()
    if state.get('kind') != 'listings':
        raise ValueError(f'{run.run_id} is not a listings run (no listings state.json)')
    today = state['today']
    # The window the prompt asked for (a run prepared before F9.4 has none: the default).
    win = state.get('window') or {}
    min_days = int(win.get('min_days') or MIN_DAYS)
    max_days = int(win.get('max_days') or MAX_DAYS)

    lg = new_ledger()
    stage = lg.stage(STAGE)
    accounts: dict = state.get('accounts', {})
    batches: list = state.get('batches', {}).get(STAGE, [])
    batch_of = {aid: n for n, b in enumerate(batches, start=1) for aid in b}

    facts: list[dict] = []
    rows: list[dict] = []
    counts = {c: 0 for c in CATEGORIES}
    extra: dict = {'run_id': run.run_id, 'today': today,
                   'window': {'min_days': min_days, 'max_days': max_days}}
    error = None
    out_path = None
    try:
        for s in state.get('skipped', []):
            stage.arrive(s['id'])
            stage.stop(s['id'], s['reason'], s['detail'] + ' (carried from prepare)')
        stage.arrive([aid for b in batches for aid in b])

        by_id, bad_batches, file_errors, no_id = _collect(responses)

        for aid in (a for b in batches for a in b):
            acc = accounts.get(aid, {})
            label = acc.get('domain') or acc.get('name') or aid
            objs = by_id.get(aid) or []
            distinct = {json.dumps(o, sort_keys=True) for o in objs}
            if not objs:
                bad = bad_batches.get(batch_of.get(aid))
                if bad:
                    stage.stop(aid, 'listings:bad_shape', f'{label}: {bad}')
                else:
                    stage.stop(aid, 'listings:no_response', f'{label}: in no response file')
                continue
            if len(distinct) > 1:
                stage.stop(aid, 'listings:bad_shape', f'{label}: {len(distinct)} conflicting answers')
                continue
            obj = objs[0]
            err = shape_error(obj)
            if err:
                stage.stop(aid, 'listings:bad_shape', f'{label}: {err}')
                continue
            domain = acc.get('domain') or norm_domain(obj.get('domain'))
            out = decide(obj, today=today, account_id=aid, domain=domain,
                         min_days=min_days, max_days=max_days)
            for i, fact in enumerate(out['facts']):
                validate_fact(fact, f'{aid} fact {i}')
            for code, detail in out['flags']:
                stage.flag(aid, code, f'{label}: {detail}')
            stage.pass_on(aid)
            facts.extend(out['facts'])
            counts[out['category']] += 1
            rows.append({'account_id': aid, 'domain': domain,
                         'name': acc.get('name') or _text(obj.get('name')),
                         'listing_model': obj.get('listing_model'),
                         'claimed': out['claimed'], 'category': out['category'],
                         'flags': [c for c, _ in out['flags']]})

        out_path = write_facts(facts_path(run), run.run_id, facts)
        extra.update({
            'facts_path': out_path,
            'facts_written': len(facts),
            'by_category': counts,
            'accounts': rows,
            'file_errors': file_errors,
            'unknown_account_ids': sorted(set(by_id) - set(batch_of)),
            'objects_without_account_id': no_id,
        })
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        extra['ingest_error'] = error

    state['ingested_at'] = now_iso()
    run.save(state)
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-listings-ingest', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'facts_path': out_path, 'facts': facts, 'report_path': report_path,
            'report': report, 'ledger': lg, 'error': error}


# -------------------------------------------------------------------- CLI

def render(result: dict, action: str) -> tuple[str, int]:
    """Printable summary + exit code. Never prints nothing."""
    lines: list[str] = []
    run, report = result['run'], result['report']
    if action == 'prepare':
        lines.append(f'run {run.run_id}')
        if result.get('window'):
            lines.append(window_line(result['window']))
        lines += result['prompts'] or ['0 prompts written: every account stopped (see ledger)']
    else:
        if result.get('error'):
            lines.append(f"ingest error: {result['error']}")
        if result.get('facts_path'):
            by = report['report'].get('by_category', {})
            lines.append(f"facts {result['facts_path']}  ({len(result['facts'])} facts: "
                         + ', '.join(f'{k} {v}' for k, v in by.items()) + ')')
    lines.append(result['ledger'].render())
    flags: dict[str, list[str]] = {}
    for stg in report.get('stages', []):
        for fl in stg.get('flags', []):
            flags.setdefault(fl['reason'], []).append(fl['id'])
    if flags:
        lines.append(f'-- {STAGE} flags (downgrades, still passed) --')
        lines += [f'  {code}  ({len(ids)})  {", ".join(ids[:5])}' for code, ids in flags.items()]
    if result.get('report_path'):
        lines.append(f"report {result['report_path']}")
    ok = report['balanced'] and not result.get('error')
    if action == 'prepare':
        ok = ok and bool(result['prompts'])
    return '\n'.join(lines), 0 if ok else 1
