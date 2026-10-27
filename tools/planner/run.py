"""
Orchestration (`context/process/04-decision-layer.md`, `06-instantly-dispatch.md`):
wires nodes 1-6 to one `Ledger('planner', ...)`, in the order demand ->
accounts -> fill (+ allocate) -> route -> research, then persists the seven
hand-off artifacts (plan, routing, research, refill, contact, facts-needed,
presence-needed) and the run report. `writeback()` is the separate node-9 entry
point, run later against a dispatch `execute` report.

Every ledger call this module makes DIRECTLY goes through `_ledger_safe`,
exactly like `tools.ingest.dispatch.Dispatcher.execute`: a bookkeeping bug
must never kill a real run, and the swallowed errors are folded into the
report via `ledger_errors` BEFORE it is written, so the persisted truth and
the printed truth agree. Calls made by `accounts.py`/`fill.py`/`route.py`/
`research.py` on their OWN stages are that module's responsibility, not
re-wrapped here.

Three of the imported sibling modules would otherwise be shadowed by a
same-named parameter or function this file defines (`sheet` is a keyword
argument on both `plan()` and `writeback()`; `accounts` is `plan()`'s batch
size; `writeback` is this module's own node-9 function) — each is imported
under an alias for exactly that reason, never for style.

`writeback_mod` is loaded via `importlib.import_module`, not `from . import
writeback`: `tools/planner/__init__.py` exposes the package-level
`tools.planner.writeback` ADAPTER FUNCTION (`writeback.writeback`, the hook
`tools.ingest.dispatch.planner_writeback` calls) under the identical name
`writeback` — the same one this submodule is named. Once `__init__.py` has
run, `tools.planner.writeback` (attribute access) resolves to that function,
so any later `from . import writeback` anywhere, this file included, would
silently rebind `writeback_mod` to the FUNCTION instead of the SUBMODULE
(Python resolves `from pkg import name` via `getattr(pkg, name)` first, and
that now succeeds before it ever considers importing a submodule).
`importlib.import_module` looks the submodule up in `sys.modules` directly
and is immune to that shadow.
"""
from __future__ import annotations

import dataclasses
import importlib
import json
import math
import os
from datetime import date, datetime

from ..ingest.attio import Attio
from ..ingest.ledger import Ledger, LedgerError
from ..ingest.report import _slugify, build_report, now_iso, write_report
from ..ingest.segment import key_and_facts

from . import allocate, fill, models, pairs, reasons, research, route
from . import accounts as accounts_mod
from . import facts as facts_mod
from . import sheet as sheet_mod

writeback_mod = importlib.import_module('.writeback', __package__)

TOOL = 'planner'


def runs_dir() -> str:
    """`<repo>/tools/planner/runs`, resolved from `__file__` — like
    `tools.ingest.report.runs_dir`, never `/tmp`, never a scratchpad; run
    reports and plan artifacts are committed."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'runs')


def _ledger_safe(errors: list, fn, *args, **kwargs) -> None:
    try:
        fn(*args, **kwargs)
    except LedgerError as e:
        errors.append(e)


def _write_json(path: str, data) -> None:
    with open(path, 'w') as f:
        f.write(json.dumps(data, indent=1))
        f.write('\n')


def _held_for_research(pick: models.PersonPick) -> bool:
    """Mirrors `research.research_list`'s own precedence without reaching
    into ledger internals: a podcast/mentorship pick is held unless its hook
    is already approved; every other lane needs no hold at all."""
    if pick.lane not in research.RESEARCH_LANES:
        return False
    hook_status = Attio.value(pick.person, 'hook_status') or ''
    return hook_status != 'approved'


def _what_if_live(rows: list[models.CampaignRow]) -> tuple[list[models.CampaignRow], list[dict]]:
    """`--what-if-live`: every Planning row read as Live, IN MEMORY only, with
    a placeholder id `whatif-row-<n>` where its id cell is blank, so a proof
    run shows what the allocator would send once the rows are flipped. The
    tab is never written; the placeholder ids make the routing.json useless
    to dispatch by construction."""
    out: list[models.CampaignRow] = []
    flipped: list[dict] = []
    for r in rows:
        if r.status != models.STATUS_PLANNING:
            out.append(r)
            continue
        out.append(dataclasses.replace(r, status=models.STATUS_LIVE,
                                       campaign_id=r.campaign_id or f'whatif-row-{r.row}'))
        flipped.append({'row': r.row, 'name': r.name, 'placeholder_id': not r.campaign_id})
    return out, flipped


def _magnet_config():
    """Sales hook x magnet (CONTEXT.md §3.6/§3.7, Rev 5, F8/A23):
    `tools.ingest.outreach_copy` (W1) is not on this branch yet, so this is
    a lazy import — `plan()` never refuses on a missing or broken config.
    Returns `(cfg, code)`; `code` is `''` on success, else the bare
    `ConfigError.code` (or the exception's type name with none) for the
    WARNING line (CONTEXT.md §3.7: `WARNING outreach copy: <code>; ...`,
    no detail)."""
    try:
        outreach_copy = importlib.import_module('tools.ingest.outreach_copy')
        return outreach_copy.load(), ''
    except Exception as e:  # noqa: BLE001 - a missing/broken config never stops the plan
        return None, getattr(e, 'code', type(e).__name__)


def _magnet_fact_names(cfg) -> tuple[str, ...]:
    """`models.ACCOUNT_FACT_NAMES` when a Live sales hook needs the listing
    signal, or any Live pair's magnet names `listing_name`, else `()` — the
    facts a magnet row's chain asks for on top of its own `required_vars`
    (`allocate.chain_fact_names`)."""
    if 'listing' in cfg.live_signals():
        return models.ACCOUNT_FACT_NAMES
    for pair in cfg.live_pairs():
        magnet = cfg.magnet(pair.magnet_id)
        if magnet is not None and 'listing_name' in magnet.placeholders:
            return models.ACCOUNT_FACT_NAMES
    return ()


def _magnet_fit_fn(cfg, facts_index, today: date):
    """`magnet_fit(cand) -> bool` for `allocate.walk`/`fill.fill`: does any
    Live pair of this candidate's level fit them right now, given the
    account's own researched facts and what they've already been sent."""
    def magnet_fit(cand) -> bool:
        acc_facts: dict[str, str] = {}
        if facts_index is not None:
            acc_facts = {name: f.value for name, f in facts_index.account.get(cand.account_id, {}).items()}
        return bool(pairs.fit(cfg, cand.level, acc_facts, cand.tried_magnets, today).options)
    return magnet_fit


def _stop_counts(stage) -> dict[str, int]:
    counts: dict[str, int] = {}
    for s in stage.to_dict()['stopped']:
        counts[s['reason']] = counts.get(s['reason'], 0) + 1
    return counts


def plan(*, attio, sheet, today: date, accounts: int = 25, apply: bool = False,
         label: str = 'planner', write_run_report: bool = True,
         report_dir: str | None = None, out_dir: str | None = None,
         cohort_path: str | None = None, what_if_live: bool = False,
         facts_paths: list[str] | None = None, facts_now: datetime | None = None,
         progress=None, file_date: date | None = None) -> dict:
    """Nodes 1-6, in order, on one `Ledger('planner', REASONS, FLAGS)`.

    `today` is the planner's day for every rule, the daily totals and the
    sheet's day column; `file_date` (default `today`, the CLI's `--date`)
    only names the artifacts and is the plan doc's `date`, so a batch can
    keep one plan date for its files while reading the real day's totals
    (`--today`, bug 32, 2026-10-09).

    Volume comes from the month tab's daily total per channel (`Total`,
    `LinkedIn total`; C5, 2026-10-05), not from lane P: when every channel's
    remaining total is 0 or missing there is nothing to send, so nothing
    downstream is worth reading and the run finishes balanced and empty
    with a `note`, still writing every artifact (empty) for a uniform
    caller. Lane P still feeds the `demand` ledger and write-back.

    Node 4 is fill + allocate: banked people per persona, one per level per
    account (the Rules tab), split over Live + Planning rows by `Share %`,
    Planning shares held, trimmed to the channel's remaining total. Every
    pick carries exactly one campaign row, and route checks only that row.

    `what_if_live` reads Planning rows as Live in memory (`_what_if_live`)
    for proofs; it is dry-run only and raises before any read when combined
    with `apply`.

    Node 2 splits the batch by size (Luka, 2026-10-08): the Rules tab's
    `51-250 share of each batch` (default 50%) from 51-250, the rest from
    11-50; the plan doc and report carry `size_split`.

    `cohort_path` (Luka, 2026-09-15): node 2 takes exactly the cohort
    file's company record ids, in file order (`accounts_mod.pick_cohort`),
    and `accounts_requested` becomes the cohort's own size; `cohort_path`
    and `cohort_ids` are recorded in the plan doc and the run report.

    `facts_paths` (`--facts`, R3 in 16-research-driven-allocation.md): the
    R1 facts files, read before anything else (an unreadable file raises
    `ValueError`), judged against `facts_mod.as_of(today, facts_now)`
    (`facts_now` None = the clock; tests pin it). With them each
    pick walks its chain head's `Fallback` chain; without them nobody walks.
    Either way `<date>-<label>-facts-needed.json` lists the accounts whose
    chains need listing facts.

    Email and LinkedIn run in parallel on different people (Luka,
    2026-10-08): fill gives the `LinkedIn total` remaining to the batch's
    LinkedIn-capable people first (L4/L3, a URL, a `strong` presence fact
    from `--facts`), everyone else goes to email, and each channel's
    Share % splits its own rows. `<date>-<label>-presence-needed.json`
    lists the LinkedIn candidates with no presence verdict yet (input of
    `python3 -m tools.finder presence`); the report carries
    `picks_by_channel`, `routed_by_channel` and `allocation.channel_split`.
    """
    if what_if_live and apply:
        raise ValueError('--what-if-live is dry-run only')
    facts_index = (facts_mod.load(facts_paths, facts_mod.as_of(today, facts_now))
                   if facts_paths else None)

    say = progress or (lambda m: None)
    started = now_iso()
    errors: list[LedgerError] = []

    led = Ledger('planner', reasons.REASONS, reasons.FLAGS)
    demand_stage = led.stage('demand')
    accounts_stage = led.stage('accounts')
    fill_stage = led.stage('fill', input='accounts')
    route_stage = led.stage('route', input='fill')
    research_stage = led.stage('research', input='route')

    # ------------------------------------------------------------- node 1
    say('node 1: reading demand and the daily totals')
    demands, demand_stops = sheet_mod.read_demand(sheet, today)

    for lane_label, reason in demand_stops:
        rid = f'lane:{lane_label}'
        _ledger_safe(errors, demand_stage.arrive, rid)
        _ledger_safe(errors, demand_stage.stop, rid, reason)
    for d in demands:
        _ledger_safe(errors, demand_stage.arrive, d.ledger_id)
        _ledger_safe(errors, demand_stage.pass_on, d.ledger_id)

    totals = sheet_mod.read_daily_totals(sheet, today)
    remaining = {ch: t.remaining for ch, t in totals.items()}
    # Lanes whose sends write-back can record (a row on the tab, P or not);
    # route FLAGS a pick on any other lane (`route:no_e_row`) and routes it
    # by its campaign; write-back stops `writeback:no_lane_row` for its E.
    e_lanes = sheet_mod.e_lanes(demands, demand_stops)
    # 04-decision-layer.md node 1 — a NUMBER IN THE REPORT ONLY; `accounts`
    # (the --accounts value) is what the run actually uses.
    accounts_suggested = math.ceil(sum(remaining.values()) / models.EXPECTED_EMAILABLE_PER_ACCOUNT)

    # The Rules tab never stops a plan: a missing tab or row is the default,
    # named in the report.
    rules, rules_note = sheet_mod.read_rules(sheet)
    max_per_level, mpl_source = sheet_mod.max_per_level(rules)
    share_51_250, share_source = sheet_mod.share_51_250(rules)

    # Read once, up front, regardless of demand — the cohort's own ids are
    # part of this run's evidence even on a short-circuit.
    cohort_ids = accounts_mod.read_cohort(cohort_path) if cohort_path else None
    accounts_requested = len(cohort_ids) if cohort_ids is not None else accounts

    note = None
    rows: list[models.CampaignRow] = []
    what_if_rows: list[dict] = []
    picked: list[models.AccountPick] = []
    refill_candidates: list[dict] = []
    size_split = None   # accounts picked per size band; None when node 2 never ran
    picks: list[models.PersonPick] = []
    result = None
    persona_module = ''
    rank_module = ''
    slice_writes: list[dict] = []
    routed: list[models.Routed] = []
    table: dict[str, dict] = {}
    person_list: list[dict] = []
    stamp_results: list[dict] = []
    flag_unqueued_notes: list[str] = []
    not_queued_ids: set[str] = set()

    if any(v > 0 for v in remaining.values()):
        # --------------------------------------------------------- node 2/3
        # One read, before any Attio read, so a tab with no live rows is
        # visible in the report even on a short run.
        say(f'daily remaining {remaining}; max {max_per_level} per level ({mpl_source}); '
            f'reading the Campaigns tab')
        rows = sheet_mod.read_campaigns(sheet)
        magnet_cfg, magnet_cfg_error = _magnet_config()
        if magnet_cfg is None:
            magnet_fact_names = models.ACCOUNT_FACT_NAMES
            say(f'WARNING outreach copy: {magnet_cfg_error}; listing research requested for magnet rows')
            # CONTEXT.md §3.7: the line reads "<code>;" — no detail after the code.
        else:
            magnet_fact_names = _magnet_fact_names(magnet_cfg)
        magnet_fit = _magnet_fit_fn(magnet_cfg, facts_index, today) if magnet_cfg is not None else None
        if what_if_live:
            rows, what_if_rows = _what_if_live(rows)
            say(f'WHAT-IF: {len(what_if_rows)} Planning row(s) read as Live in memory')
        for r in rows:
            if r.name_mismatch:
                say(f'route:row_name_mismatch — row {r.row} {r.name} ({r.status}): '
                    f'{r.name_mismatch}; it routes nobody until the name and columns agree')
        for bad in allocate.bad_fallbacks(rows):
            say(f'bad Fallback — row {bad["row"]} {bad["name"]} -> {bad["fallback"]!r}: '
                f'{bad["detail"]}; its chain ends at row {bad["row"]}')
        for bad in allocate.linkedin_rows_below_l3(rows):
            say(f'fill:linkedin_level — row {bad["row"]} {bad["name"]} ({bad["status"]}): '
                f'{bad["detail"]}; nobody below L3 ever takes it')
        if facts_index is not None:
            say(f'facts: {facts_index.summary}')
        persona_fn, persona_module = fill.load_persona_fn()
        rank_fn, rank_module = fill.load_rank_fn()
        # People whose email lookup failed are account supply only while
        # LinkedIn can take them (2026-10-08); off, the email-only bank.
        linkedin_supply = accounts_mod.linkedin_on(rows, remaining)

        if cohort_ids is not None:
            say(f'node 2/3: picking the {len(cohort_ids)}-account cohort ({cohort_path})')
            picked, refill_candidates = accounts_mod.pick_cohort(
                attio, cohort_ids, today=today, stage=accounts_stage, rows=rows,
                persona_fn=persona_fn, linkedin=linkedin_supply)
            size_split = accounts_mod.size_split(picked, None)
        else:
            say(f'node 2/3: picking up to {accounts} accounts, {share_51_250}% 51-250 '
                f'({share_source})')
            picked, refill_candidates = accounts_mod.pick_accounts(
                attio, accounts, today=today, stage=accounts_stage, rows=rows,
                persona_fn=persona_fn, share_51_250=share_51_250, linkedin=linkedin_supply)
            size_split = accounts_mod.size_split(
                picked, accounts_mod.size_targets(accounts, share_51_250))
            size_split.update(share_51_250=share_51_250, share_source=share_source)
        say(f"node 2/3: picked by size {size_split['picked']}, targets "
            f"{size_split['targets']}, short {size_split['short']}")

        # ------------------------------------------------------------ node 4
        say(f'node 4: fill + allocate over {len(picked)} account(s)')
        result = fill.fill(picked, fill_stage, today=today, rows=rows,
                           max_per_level=max_per_level, remaining=remaining,
                           rank_fn=rank_fn, persona_fn=persona_fn, facts=facts_index,
                           magnet_fact_names=magnet_fact_names, magnet_fit=magnet_fit)
        picks = result.picks
        stops = _stop_counts(fill_stage)
        say(f'node 4: {len(picks)} pick(s); persona sources {result.persona_counts}; '
            f'held {stops.get("fill:held_planning", 0)}, '
            f'trimmed {stops.get("fill:over_daily_total", 0)}, '
            f'no row fits {stops.get("fill:no_row_fits", 0)}; walk {result.allocation["walk"]}')
        split = result.allocation['channel_split']
        say(f"node 4: picks by channel {split['picks']}; LinkedIn remaining "
            f"{split['linkedin_remaining']}, capable {split['capable']}, presence "
            f"{split['presence']}, presence-needed {split['presence_needed']}")

        for d in demands:
            got = sum(1 for p in picks if models.lane_key(p.channel, p.lane)
                      == models.lane_key(d.channel, d.lane))
            if got < d.planned:
                _ledger_safe(errors, demand_stage.flag, d.ledger_id, 'demand:capped_by_supply')

        # A slice derived at fill time becomes the person's slice on record
        # under --apply (the same merge research.stamp_hook_status uses), so
        # the next plan and the account's active_slices read it back.
        derived = [p for p in picks if p.slice_derived]
        for p in derived:
            written, err = False, None
            if apply:
                try:
                    attio.merge('people', p.record_id, {'slice': p.slice})
                    written = True
                except Exception as e:  # never let a write kill the plan
                    err = str(e)[:200]
            slice_writes.append({'record_id': p.record_id, 'slice': p.slice,
                                 'written': written, 'error': err})
        say(f'node 4: {len(derived)} slice(s) derived' + (' and written' if apply else ' (dry)'))

        # ------------------------------------------------------------ node 5
        say(f'node 5: routing {len(picks)} pick(s)')
        routed, table = route.route_picks(picks, rows, route_stage, e_lanes)

        # ------------------------------------------------------------ node 6
        say(f'node 6: research trigger over {len(routed)} routed pick(s)')
        person_list, stamps = research.research_list(routed, research_stage)
        stamp_results = research.stamp_hook_status(attio, stamps, apply=apply)

        # ------------------------------------------------------------ node 3 (diagnostics)
        # `picks` arrived (and passed/stopped) at `fill_stage`, never
        # `accounts_stage` (accounts.flag_unqueued's own docstring) — a
        # person id flagged on `accounts_stage` raises `LedgerError` because
        # that stage only ever arrives company ids.
        flag_unqueued_notes, not_queued_ids = accounts_mod.flag_unqueued(
            attio, picks, fill_stage)
    else:
        note = 'no daily total: every channel total is 0 or missing'
        say(note)

    # ---------------------------------------------------------- artifacts
    out_directory = out_dir or runs_dir()
    os.makedirs(out_directory, exist_ok=True)
    date_str = (file_date or today).isoformat()
    # A what-if run never takes the day's real names: dispatch and its
    # write-back read `<date>-plan.json` / `<date>-routing.json`.
    stem = f'{date_str}-whatif-{_slugify(label)}' if what_if_live else date_str
    plan_path = os.path.join(out_directory, f'{stem}-plan.json')
    routing_path = os.path.join(out_directory, f'{stem}-routing.json')
    research_path = os.path.join(out_directory, f'{stem}-research.json')
    refill_path = os.path.join(out_directory, f'{stem}-refill.json')
    contact_path = os.path.join(out_directory, f'{date_str}-{_slugify(label)}-contact.json')
    facts_needed_path = os.path.join(out_directory,
                                     f'{date_str}-{_slugify(label)}-facts-needed.json')
    presence_needed_path = os.path.join(out_directory,
                                        f'{date_str}-{_slugify(label)}-presence-needed.json')

    routed_by_id = {r.pick.ledger_id: r for r in routed}
    pick_dicts = []
    for p in picks:
        r = routed_by_id.get(p.ledger_id)
        d = p.to_dict()
        d['campaign_ids'] = list(r.campaign_ids) if r else []
        d['use_cases'] = list(r.use_cases) if r else []
        d['segment_key'] = key_and_facts(p.person, p.company)[0]
        d['hold'] = _held_for_research(p)
        # `queued` is node 3's own diagnostic (`flag_unqueued`), snapshotted
        # at PLAN time — `writeback.went_ids` reads it to keep a pick that
        # never reached the Campaign queue from being credited as "went"
        # just because dispatch's own ledger never saw it to stop it either.
        d['queued'] = p.record_id not in not_queued_ids
        pick_dicts.append(d)
    # C3: the contact step's input — routed picks with no sendable email yet
    # (held-for-research picks included: their email is needed either way),
    # plus Email picks with a fresh email that are not in the Campaign queue:
    # the contact step is the only step that queues, and it stops them
    # `contact:on_file` with no lookup and queues them (bug 4, 2026-10-09:
    # five approved emails were never sent because nothing queued them).
    contact_dicts = [d for d in pick_dicts
                     if (d.get('needs_contact')
                         or (not d.get('queued', True) and d.get('channel') != models.LINKEDIN))
                     and d['campaign_ids']]

    demand_entries = [
        {'lane': d.lane, 'label': d.label, 'planned': d.planned, 'executed': d.executed}
        for d in demands
    ]
    demand_entries += [
        {'lane': None, 'label': lane_label, 'planned': 0, 'stop': reason}
        for lane_label, reason in demand_stops
    ]
    daily_totals = {ch: t.to_dict() for ch, t in totals.items()}
    allocation = result.allocation if result is not None else {}
    reverify = result.reverify if result is not None else []
    facts_needed = result.facts_needed if result is not None else []
    presence_needed = result.presence_needed if result is not None else []
    facts_summary = facts_index.summary if facts_index is not None else None
    picks_by_channel = _by_channel(p.channel for p in picks)
    routed_by_channel = _by_channel(r.channel for r in routed)

    plan_doc = {
        'date': date_str,
        'accounts_requested': accounts_requested,
        'accounts_suggested': accounts_suggested,
        'cohort_path': cohort_path,
        'cohort_ids': list(cohort_ids) if cohort_ids is not None else [],
        'what_if_live': what_if_live,
        'what_if_rows': what_if_rows,
        'max_per_level': max_per_level,
        'max_per_level_source': mpl_source,
        'size_split': size_split,
        'daily_totals': daily_totals,
        'allocation': allocation,
        'demand': demand_entries,
        'accounts': [p.to_dict() for p in picked],
        'picks': pick_dicts,
        'routing_path': routing_path,
        'research_path': research_path,
        'refill_path': refill_path,
        'contact_path': contact_path,
        'facts_paths': list(facts_paths or []),
        'facts_needed_path': facts_needed_path,
        'presence_needed_path': presence_needed_path,
    }

    _write_json(plan_path, plan_doc)
    # The routing table plus this batch's allowlist and channel maps, built
    # from the very `pick_dicts` list `plan_doc['picks']` was just written
    # from, plus `routed` (node 5's own output) — one source, so the plan
    # and the allowlist can never disagree. Dispatch bounds its run to
    # these ids (`dispatch.routing_people`); without the key it would route
    # the whole Campaign queue by segment, which is how a 25-account batch
    # held 791 people on 2026-09-15.
    _write_json(routing_path, route.with_people(table, pick_dicts, routed))
    _write_json(research_path, person_list)
    _write_json(refill_path, {
        'refill_accounts': refill_candidates,   # picked accounts never searched (people_found_at empty)
        'reverify_people': reverify,            # an email on file older than the bench age
    })
    _write_json(contact_path, contact_dicts)
    # R3: research's input (`listings prepare --accounts`), written by every
    # plan, `[]` when no chain needs listing facts.
    _write_json(facts_needed_path, facts_needed)
    # 2026-10-08: `tools.finder presence --needed`'s input, written by every
    # plan, `[]` when LinkedIn is closed or every candidate has a verdict.
    _write_json(presence_needed_path, presence_needed)

    # -------------------------------------------------------------- report
    ended = now_iso()
    extra = {
        'slice_writes': slice_writes,
        'accounts_requested': accounts_requested,
        'accounts_suggested': accounts_suggested,
        'cohort_path': cohort_path,
        'cohort_ids': list(cohort_ids) if cohort_ids is not None else [],
        'accounts_picked': len(picked),
        # Luka, 2026-10-08: half 51-250, half 11-50. `short` names a band
        # with too few eligible accounts (the other band's spares filled in).
        'size_split': size_split,
        'refill_candidates': len(refill_candidates),
        'find_accounts': len(refill_candidates),
        'reverify_candidates': len(reverify),
        'picks': len(picks),
        'routed': len(routed),
        # Email and LinkedIn in parallel (Luka, 2026-10-08): the split the
        # daily totals produced, and the LinkedIn-capable people whose
        # presence still has to be read.
        'picks_by_channel': picks_by_channel,
        'routed_by_channel': routed_by_channel,
        'presence_needed': len(presence_needed),
        'contact_picks': len(contact_dicts),
        'person_list': len(person_list),
        'stamps': stamp_results,
        'flag_unqueued_notes': flag_unqueued_notes,
        'what_if_live': what_if_live,
        'what_if_rows': what_if_rows,
        'facts': facts_summary,
        'facts_needed': len(facts_needed),
        'max_per_level': max_per_level,
        'max_per_level_source': mpl_source,
        'rules_note': rules_note,
        'daily_totals': daily_totals,
        'e_lanes': sorted(e_lanes),
        'allocation': allocation,
        'persona_derivation': result.persona_counts if result is not None else {},
        'persona_module': persona_module,
        'rank_module': rank_module,
        # Every Live/Planning email row whose name disagrees with its
        # Approach/copy-angle columns — listed even when no pick reached it
        # (a Planning row would otherwise stay invisible until flipped Live).
        'campaign_rows_name_mismatch': [
            {'row': r.row, 'name': r.name, 'status': r.status,
             'reason': 'route:row_name_mismatch', 'detail': r.name_mismatch}
            for r in rows if r.name_mismatch
        ],
        # Every Live/Planning row whose Fallback ends its chain early (names
        # no Live/Planning row at its level, two rows, or loops back).
        'campaign_rows_bad_fallback': allocate.bad_fallbacks(rows),
        # Every Live/Planning LinkedIn row whose target_level names L2/L1:
        # LinkedIn takes L4/L3 only, so nobody at that level ever gets it.
        'campaign_rows_linkedin_level': allocate.linkedin_rows_below_l3(rows),
    }
    if note:
        extra['note'] = note

    kwargs = dict(tool='planner', label=label, ledger=led, started=started, ended=ended,
                 cost={}, applied=apply, extra=extra, ledger_errors=errors)
    if write_run_report:
        report_path, report = write_report(directory=report_dir, **kwargs)
    else:
        report_path, report = None, build_report(**kwargs)

    report['ledger_rendered'] = led.render()
    report['artifacts'] = {
        'plan': plan_path,
        'routing': routing_path,
        'research': research_path,
        'refill': refill_path,
        'contact': contact_path,
        'facts_needed': facts_needed_path,
        'presence_needed': presence_needed_path,
        'run_report': report_path,
    }
    return report


def _by_channel(channels) -> dict[str, int]:
    """`{'Email': n, 'LinkedIn': n}`, both keys always present."""
    out = {ch: 0 for ch in models.CHANNELS}
    for ch in channels:
        out[ch] = out.get(ch, 0) + 1
    return out


def writeback(*, attio, sheet, dispatch_report: dict, plan_doc: dict, today: date,
              apply: bool = False, force: bool = False, label: str = 'writeback',
              write_run_report: bool = True, report_dir: str | None = None,
              progress=None) -> dict:
    """Node 9. One `Ledger('planner', ...)` with two stages:

      `writeback` — one row per lane (`lane:<label>`), from
        `sheet.read_demand(sheet, today)` so the E cell's row/column are the
        live ones. `writeback.went_ids` + `writeback.executed_by_lane` turn
        the dispatch report and the plan doc into a per-lane executed count;
        `sheet.write_executed` writes E under `--apply` and returns each
        lane's outcome. `writeback.lane_by_campaign_id` is a CROSS-CHECK
        only (recorded in the report, `sheet.write_executed`'s own outcome
        drives the primary pass/stop) — a campaign id whose rows disagree on
        approach cannot be resolved to one lane, so it never overrides a
        decision `write_executed` already made.

      `sweep` — one row per account in `plan_doc`, from
        `writeback.sweep_updates()` (decides `sweep:not_dispatched` /
        `sweep:no_company` with no Attio read) and
        `writeback.apply_sweep_state()` (the one Attio write, under
        `--apply`, and `sweep:already_in_sequence` / `sweep:failed`).
    """
    say = progress or (lambda m: None)
    started = now_iso()
    errors: list[LedgerError] = []

    led = Ledger('planner', reasons.REASONS, reasons.FLAGS)
    wb_stage = led.stage('writeback')
    sweep_stage = led.stage('sweep')

    say('writeback: reading today\'s lane rows and the Campaigns tab')
    # Every lane row, P filled or blank: a lane with no P still gets sends
    # under Share % allocation, and the Total row's E sums these rows.
    demands, demand_stops = sheet_mod.read_demand(sheet, today, include_unplanned=True)
    rows = sheet_mod.read_campaigns(sheet)

    # `read_demand`'s own stops (e.g. every row `demand:no_day_column` when
    # today has no P/E column at all) are node 1's vocabulary, not this
    # stage's — `wb_stage`'s closed list only knows `writeback:*` codes.
    # Without this, a missing day column left `demands` empty, wrote zero E
    # cells, and this stage arrived nothing at all: a silent, "trivially
    # balanced" no-op with no reason recorded anywhere in the run report.
    #
    # `lane_label` (fixed 2026-09-16, not `label`): this loop used to reuse
    # the `label` NAME, silently shadowing this function's own `label`
    # parameter (default `'writeback'`) for the rest of the function body —
    # `kwargs = dict(..., label=label, ...)` further down then built the
    # run's `run_id` off whatever lane happened to be the LAST one iterated
    # here. The live incident report shows exactly this: an adapter run
    # labelled "Partnerships" / run_id "2026-09-15-partnerships-3" that had
    # nothing to do with a Partnerships run at all.
    for lane_label, reason in demand_stops:
        rid = f'lane:{lane_label}'
        wb_reason = 'writeback:no_day_column' if reason == 'demand:no_day_column' \
            else 'writeback:no_lane_row'
        _ledger_safe(errors, wb_stage.arrive, rid)
        _ledger_safe(errors, wb_stage.stop, rid, wb_reason, detail=reason)

    went, went_notes = writeback_mod.went_ids(dispatch_report, plan_doc)
    executed = writeback_mod.executed_by_lane(plan_doc, went)
    lane_cross_check, disagreeing_ids = writeback_mod.lane_by_campaign_id(rows)

    # Sends on a lane with no row at all have nowhere to go; say so per lane
    # (route stops such picks at plan time, so this only fires for a plan
    # made before the row was deleted).
    row_lanes = {models.lane_key(d.channel, d.lane) for d in demands}
    if not any(reason == 'demand:no_day_column' for _label, reason in demand_stops):
        for key in sorted(k for k, n in executed.items() if n and k not in row_lanes):
            rid = f'lane:{key}'
            _ledger_safe(errors, wb_stage.arrive, rid)
            _ledger_safe(errors, wb_stage.stop, rid, 'writeback:no_lane_row',
                         detail=f'{executed[key]} sent on {key}, which has no row on the month tab')

    say(f'writeback: writing E for {len(demands)} lane(s)')
    outcomes = sheet_mod.write_executed(sheet, today, demands, executed, apply=apply, force=force)
    for d, outcome in zip(demands, outcomes):
        rid = d.ledger_id
        _ledger_safe(errors, wb_stage.arrive, rid)
        stop = outcome.get('stop')
        if stop:
            _ledger_safe(errors, wb_stage.stop, rid, stop, outcome.get('detail') or '')
        else:
            _ledger_safe(errors, wb_stage.pass_on, rid)
            # write_executed's own docstring: the CALLER turns "previous
            # non-empty and force" into the overwrite flag, since it already
            # holds both d.executed and force.
            if outcome.get('previous') and force:
                _ledger_safe(errors, wb_stage.flag, rid, 'writeback:overwrote')

    say(f'sweep: {len(plan_doc.get("accounts", []))} account(s) from this plan')
    updates = writeback_mod.sweep_updates(plan_doc, went)
    results = writeback_mod.apply_sweep_state(attio, updates, apply=apply)
    for r in results:
        rid = r.get('record_id') or f'sweep:no-record:{r.get("name") or "unknown"}'
        _ledger_safe(errors, sweep_stage.arrive, rid)
        stop = r.get('stop')
        if stop:
            _ledger_safe(errors, sweep_stage.stop, rid, stop, r.get('detail') or '')
        else:
            _ledger_safe(errors, sweep_stage.pass_on, rid)

    ended = now_iso()
    extra = {
        'went': sorted(went),
        'went_notes': went_notes,
        'executed_by_lane': executed,
        'lane_cross_check': lane_cross_check,
        'lane_cross_check_disagreeing': disagreeing_ids,
    }
    kwargs = dict(tool='planner', label=label, ledger=led, started=started, ended=ended,
                 cost={}, applied=apply, extra=extra, ledger_errors=errors)
    if write_run_report:
        report_path, report = write_report(directory=report_dir, **kwargs)
    else:
        report_path, report = None, build_report(**kwargs)

    report['ledger_rendered'] = led.render()
    report['run_report'] = report_path
    return report
