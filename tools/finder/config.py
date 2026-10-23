"""
Loads `config.json` next to this module. The in-code default below is the
exact same shape and the same numbers as the file on disk
(`test_config.test_default_matches_file` holds them together), so a missing
file never crashes a run. A file that is there but is not a JSON object
raises `ValueError` instead of silently falling back (2026-10-09, bug
37: the fallback had drifted to Anymailfinder at 3.6x its price and 7 of
the 13 team-page paths).

Unit costs are grounded, not guessed: the Apify figures are measured in
`context/research/people-finder-bakeoff-2026-09-10.md`; Findymail Business
$249/15,000 and Prospeo Pro $249/15,000 = $0.0166 each, from
`context/process/decisions.md`; Anymailfinder $0.02 a credit (the 10k pack
bought 2026-09-15; $0.0725 was the old $29/400 plan). Rungs 4 and
5 (2026-10-08): Icypeas Basic $19/1,000 = $0.019 a find, Enrow Start plan
$0.017 a find; misses are free on both. `llm_classify` is the model tail (`tools/ingest/llm.py` over OpenRouter): measured
2026-09-15 on `qwen/qwen3.7-flash`, 30 unclassifiable PM titles in one
batch, 697 prompt + 4,992 completion tokens, $0.00067 total = $0.0000223 a
title, rounded up to $0.000025. It is an estimate per title sent, not a
receipt — OpenRouter reports the true cost per request and `llm.py` (which
this tool only reads) does not return it.

There is no `catch_all_actor` any more: catch-all is decided by
`convention.probe_catch_all`'s garbage-address control on
`verifier_actor` itself (2026-09-15), so `catch_all_probe` in
`unit_cost_usd` is vulnv's own $0.002 a check, charged three times per
domain.

The two candidate caps, `per_slice_candidates` and
`candidates_per_account`, are rank's discovery limits, NOT the dispatch
rule: one active person per slice is enforced later, at fill time, where
the lane is actually known (`tools/planner/fill.py`). See rank.py's
docstring for why they were raised on 2026-09-15.

The find path (2026-10-05) adds three blocks and five unit costs, never
changing a key above. `persona_pulls` is byte-for-byte the `recommended`
block of `runs/2026-10-05-persona-filter-runs.json`; `expected_profiles` are
that day's measured per-account means (5.3/10.9/1.6/6.5) rounded up.
`team_pages` lists the usual paths and the people words a page must hold.
The new unit costs are estimates for the budget GATE only: `persona_profile`
is Short mode's $4 per 1k, `persona_pull_run` a per-run start fee,
`exa_search` one Exa search with contents, `llm_extract` one extraction
call per account, `llm_persona` one title sent to the model tail. Real
spend is charged when the vendor reports it (Apify `usageTotalUsd`, Exa
`costDollars.total`, OpenRouter `usage.cost`).

True Apify prices (2026-10-14 audit, `context/research/cost-reduction-2026-10-14.md`),
read off each actor's runs (`pricingInfo.pricingPerEvent`, our Scale plan):
company-employees $0.02 an `actor-start` + $0.0025 a `short-profile`
(`persona_pull_run`, `persona_profile`; the 10-05 guesses were $0.01 and
$0.004, so the logs ran low); vulnv $0.002 a result + $0.00005 a run
(`verify` / `catch_all_probe`, `verify_run`); profile-scraper $0.004 a
profile; profile-posts $0.00175 a post, $0.001 a profile with no post, $0.00005
a run (`presence_post`, `presence_post_none`, `presence_post_run`);
profile-comments $0.002 a comment. Apify's own bill is what is charged
(`apify.run_cost`); these are the gate's estimates and the floor used only
when a run reports nothing.

Smaller pulls and a bank cap (Luka, 2026-10-12). In October the biggest 37
of ~560 accounts banked 21-52 people each, about 28% of everyone banked,
mostly leasing agents from the L pull at big firms, while the loop works
about one person per level per account per cycle. So E and O return at
most 15 profiles each (`persona_pulls.common`; one company per run in
`one_by_one` mode, so `maxItems` is per company too); X, the owners the
seniority tag misses, keeps 50 in its own block. The one "Leasing" pull is
split: L (managers and above, 10) and A (agents and consultants, 5), so 15
leasing profiles at tipton (12 agents) can no longer crowd out its only
leasing manager. `expected_profiles` L 6 + A 5 keeps the old L estimate of
11 (October's single-account L pulls averaged 5.6 profiles). No size gate:
big accounts are still searched, only limited. Banking is NOT capped (Luka,
2026-10-12: "bank everyone found, searches are just limited" / "i dont want
to pay for research and not save it"): `bank_per_level_cap` and
`bank_per_account_cap` are null; cap.py stays as an off-by-default limit.

`persona_pulls.batch` (Luka, 2026-10-14, `prepull.py`): the round's E, L, O
and X pulls batched `chunk` company pages a run (the actor's limit is 10;
past it LinkedIn "will miss some profiles"), cached for `ttl_days` for the
finder to read. `enabled` false (as it stays): prepull does nothing and
every pull is a single run. A is never batched whatever `keys` says: a batch
has no per-company cap, and A's 5 is the only cap that binds (64 times in
337 reports). Its keys are the five-pull set; with `active` ["M"] nothing
the finder runs matches a prepull entry.

One merged search, `M` (Luka, 2026-10-14: "approved for future batches,
expecting 50% cost savings"; `context/research/people-search-v2-2026-10-14.md`).
Start fees were 80% of the people-search bill and most of the five runs
came back with 0-2 people. LinkedIn reads a title list as "any of these", so
one run whose `jobTitles` is L's + A's + X's titles + "Operations" +
"Leasing" + 8 executive spellings only E's seniority tag found (48 titles,
de-duplicated in that order) returns the people the five did: on the live
test of 20 accounts, 90 of 90 L3/L4, 98% of the people at the firm, no new
wrong attribution, $6.21 per 100 accounts projected against $12.38. No
seniority filter, no exclusions (the seniority filters are what lost people
when batched), one company a run (`one_by_one`), at most 200 profiles
(largest firm seen: 83). Agents are no longer cut to 5 at search level:
everyone found is banked, and at 200 the cap never binds, so agents cannot
crowd a manager out. `persona_pulls.active` names the pulls `find` runs;
E, L, A, O and X stay defined so the rollback is one line: `active` back
to ["E", "L", "A", "O", "X"]. `expected_profiles.M` 22 is the test's mean
(about 12 at 11-50 employees, 32 at 51-250; the gate only needs the order
of magnitude against a $0.50 cap, so one number).

Email lookups in parallel (2026-10-16, `context/research/parallelization-plan-2026-10-16.md`).
`finder_order` is Findymail, Prospeo, Anymailfinder: Icypeas and Enrow found
2 sendable emails in 4 rounds and were the slowest rungs (one polled search
at a time). Their blocks and prices stay, so restoring them is the one
`finder_order` line, with "icypeas", "enrow" back at the end. Findymail and
Anymailfinder look up `max_concurrent` 8 people at a time (8 x 4 batches is
11% of Findymail's documented 300 at once; Anymailfinder documents no
limit); a vendor with no block, or `max_concurrent` 1, looks up one at a
time, the pre-2026-10-16 behaviour. The ICP pre-check runs
`icp.max_concurrent` 32 model calls at once (8 before, the off switch).

`cache_ttl_days` (the repeat-search cache, 2026-10-14): 32% of Apify spend
since 10-12 was the same page searched again on a relaunch. Every single
run that succeeds with people is written to the run's own
`runs/<date>-<label>-pulls.jsonl` (prepull's entry format), and any `find`
reading the same page, pull and filters within this many days takes it
from there for $0 (`pulls.py`). 0 turns the cache off: nothing read or
written, every pull searched live (the exact pre-2026-10-14 behaviour).
"""
from __future__ import annotations

import copy
import json
import os

DEFAULT: dict = {
    'usd_per_run': 30,
    'roster_cap': 50,
    'picks_per_account': 10,
    'per_slice_candidates': 3,
    'candidates_per_account': 12,
    # The find path's bank cap (cap.py, 2026-10-12): how many of the people
    # one account's sources found reach the people CSV and so the bank.
    'bank_per_level_cap': None,     # Luka 2026-10-12: bank everyone found
    'bank_per_account_cap': None,   # (searches are the limit, not the bank)
    'consecutive_refusals_stop': 3,
    'drop_on_resolve_failure': False,
    'catch_all_mx_probe': False,
    # Icypeas and Enrow dropped 2026-10-16 (docstring); restore = add
    # 'icypeas', 'enrow' back at the end.
    'finder_order': ['findymail', 'prospeo', 'anymailfinder'],
    # Lookups in flight at once per vendor (finders.Finder.find); 1 = one at
    # a time, the pre-2026-10-16 behaviour and every other vendor's default.
    'findymail': {'max_concurrent': 8},
    'anymailfinder': {'max_concurrent': 8},
    # Icypeas and Enrow start a search, then poll it (finders.PollingFinder).
    # Icypeas' read route allows 30 calls a minute, so its interval stays at
    # 2s or more; Enrow's GET is not rate limited. A search still pending at
    # the timeout is a vendor error, never a miss.
    'icypeas': {'poll_interval_s': 3, 'poll_timeout_s': 60},
    'enrow': {'poll_interval_s': 3, 'poll_timeout_s': 60},
    'apify': {
        'roster_actor': 'harvestapi~linkedin-company-employees',
        'profile_actor': 'harvestapi~linkedin-profile-scraper',
        'profile_mode': 'Profile details no email ($4 per 1k)',
        'verifier_actor': 'vulnv~email-validator',
    },
    'unit_cost_usd': {
        'roster_profile': 0.004,
        'profile_resolve': 0.004,
        'verify': 0.002,
        'catch_all_probe': 0.002,
        'findymail_find': 0.0166,
        'prospeo_find': 0.0166,
        'anymailfinder_find': 0.02,
        'icypeas_find': 0.019,
        'enrow_find': 0.017,
        'llm_classify': 0.000025,
        # True prices, 2026-10-14 audit (docstring): Short profile and start fee.
        'persona_profile': 0.0025,
        'persona_pull_run': 0.02,
        'exa_search': 0.01,
        'llm_extract': 0.003,
        'llm_persona': 0.00005,
        'exa_company': 0.007,
        'llm_icp': 0.0005,
        # presence: the profile scraper's $4 per 1k; posts and comments at
        # their true per-event prices (2026-10-14 audit, docstring).
        'presence_profile': 0.004,
        'presence_post': 0.00175,
        'presence_post_none': 0.001,
        'presence_post_run': 0.00005,
        'presence_comment': 0.002,
        # vulnv's start fee per run, on top of `verify` / `catch_all_probe`.
        'verify_run': 0.00005,
    },
    # `python3 -m tools.finder presence` (presence.py): actor names and the
    # default soft cap. Field names confirmed by a 3-profile live read,
    # 2026-10-08 ($0.008): profile `urls`/`profileIds` -> `connectionsCount`,
    # `currentPosition[].companyName/companyLinkedinUrl`, `originalQuery`;
    # posts `targetUrls` -> `postedAt.date`, `query.targetUrl`; comments
    # `profiles` -> `createdAt`, `query.profile`.
    'presence': {
        'profile_actor': 'harvestapi~linkedin-profile-scraper',
        'profile_mode': 'Profile details no email ($4 per 1k)',
        'posts_actor': 'harvestapi~linkedin-profile-posts',
        'comments_actor': 'harvestapi~linkedin-profile-comments',
        'usd_per_run': 0.25,
        'timeout_s': 600,
    },
    'persona_pulls': {
        'actor': 'harvestapi~linkedin-company-employees',
        'common': {
            'companyBatchMode': 'one_by_one',
            'profileScraperMode': 'Short ($4 per 1k)',
            'maxItems': 15,
            'maxItemsPerCompany': 15,
        },
        'pulls': {
            'E': {'seniorityLevelIds': ['310', '320']},
            # Leasing split in two (2026-10-12): managers and above (the
            # personas.json Head of leasing / Leasing manager families) at
            # 10, agents and consultants at 5, so a big firm's agents never
            # crowd its leasing manager out of one shared "Leasing" pull.
            # The actor's title match is loose (on tipton the L titles alone
            # still returned 3 Leasing Specialists in 10), so L excludes A's
            # titles: 4 of 4 managers and above, no agents (hand call,
            # 2026-10-12). Keep L's exclusions equal to A's jobTitles.
            'L': {
                'jobTitles': ['Leasing Manager', 'Manager of Leasing', 'Leasing Team Lead',
                              'Leasing Lead', 'Leasing Supervisor', 'Leasing Director',
                              'Director of Leasing', 'Head of Leasing', 'VP Leasing',
                              'VP of Leasing', 'Vice President of Leasing', 'SVP Leasing',
                              'Regional Leasing'],
                'excludeCurrentJobTitles': ['Leasing Agent', 'Leasing Consultant',
                                            'Leasing Specialist', 'Leasing Professional',
                                            'Leasing Associate'],
                'maxItems': 10,
                'maxItemsPerCompany': 10,
            },
            'A': {
                'jobTitles': ['Leasing Agent', 'Leasing Consultant', 'Leasing Specialist',
                              'Leasing Professional', 'Leasing Associate'],
                'maxItems': 5,
                'maxItemsPerCompany': 5,
            },
            'O': {'seniorityLevelIds': ['300', '220'], 'jobTitles': ['Operations']},
            'X': {
                'jobTitles': ['Owner', 'Co-Owner', 'President', 'CEO', 'Chief Executive Officer',
                              'COO', 'Chief Operating Officer', 'CFO', 'Chief Financial Officer',
                              'Chief', 'Founder', 'Co-Founder', 'Designated Broker',
                              'Managing Broker', 'Broker/Owner', 'Broker of Record',
                              'Managing Partner', 'Partner', 'Managing Member', 'Principal'],
                'excludeSeniorityLevelIds': ['310', '320'],
                'maxItems': 50,
                'maxItemsPerCompany': 50,
            },
            # The one merged search (Luka, 2026-10-14; docstring): L's, A's
            # and X's titles, O's "Operations", the old one-word "Leasing",
            # and 8 executive spellings only E's seniority tag used to find.
            # No seniority filter and no exclusions, one company a run.
            'M': {
                'jobTitles': ['Leasing Manager', 'Manager of Leasing', 'Leasing Team Lead',
                              'Leasing Lead', 'Leasing Supervisor', 'Leasing Director',
                              'Director of Leasing', 'Head of Leasing', 'VP Leasing',
                              'VP of Leasing', 'Vice President of Leasing', 'SVP Leasing',
                              'Regional Leasing',
                              'Leasing Agent', 'Leasing Consultant', 'Leasing Specialist',
                              'Leasing Professional', 'Leasing Associate',
                              'Owner', 'Co-Owner', 'President', 'CEO', 'Chief Executive Officer',
                              'COO', 'Chief Operating Officer', 'CFO', 'Chief Financial Officer',
                              'Chief', 'Founder', 'Co-Founder', 'Designated Broker',
                              'Managing Broker', 'Broker/Owner', 'Broker of Record',
                              'Managing Partner', 'Partner', 'Managing Member', 'Principal',
                              'Operations', 'Leasing',
                              'CIO', 'CMO', 'CTO', 'EVP', 'Executive VP', 'Proprietor',
                              'Presidente', 'Propietario'],
                'maxItems': 200,
                'maxItemsPerCompany': 200,
            },
        },
        # The pulls `find` runs, in order. Rollback to the five searches of
        # 2026-10-12: ['E', 'L', 'A', 'O', 'X'] (one line, nothing else).
        'active': ['M'],
        'expected_profiles': {'E': 6, 'L': 6, 'A': 5, 'O': 2, 'X': 7, 'M': 22},
        'max_concurrent': 50,
        'timeout_s': 900,
        # The repeat-search cache (pulls.py): a single run's answer is
        # reused for this long instead of paying for the same search again.
        'cache_ttl_days': 3,
        # The batched prepull (prepull.py, Luka 2026-10-14; docstring): off
        # until a live 10-account check passes. A never batches.
        'batch': {'enabled': False, 'keys': ['E', 'L', 'O', 'X'], 'chunk': 10, 'ttl_days': 3},
    },
    'team_pages': {
        'paths': ['/about', '/team', '/our-team', '/leadership', '/about-us', '/who-we-are',
                  '/company', '/meet-our-team', '/meet-the-team', '/staff', '/our-staff',
                  '/contact-us', '/contact'],
        'keywords': ['president', 'ceo', 'chief', 'founder', 'owner', 'principal', 'partner',
                     'director', 'vice president', 'vp', 'head of', 'leasing', 'operations',
                     'manager', 'broker'],
        'max_chars': 30000,
        'fetch_timeout_s': 20,
        'max_concurrent': 10,
        'exa_num_results': 3,
        'exa_max_chars': 15000,
    },
    # The LinkedIn repair's Exa search (identity.repair_linkedin; 2026-10-23
    # cost trim, context/process/19-exa-cost-trim.md). Each switch off =
    # the behaviour before. own_domain_only: search the firm's own site, 1
    # result. The two skips:
    # no Exa when the homepage was read and carries no company link, and no
    # repair at all when the website already gave people for the account.
    # Live check 2026-10-23 (19-exa-cost-trim.md): on 8 accounts the repair
    # had fixed, the old search found all 8 pages, own_domain_only found 0 at
    # the same $0.007, and all 8 homepages were read with NO company link, so
    # skip_without_homepage_link would have lost every one. Both stay off.
    'exa_repair': {'own_domain_only': False, 'skip_without_homepage_link': False,
                   'skip_when_site_found_people': True},
    'persona_model': {'batch': 40},
    # The identity command's ICP pre-check (2026-10-08): one cheap-model
    # call an account, capped per run; `llm_icp` above is the gate's
    # estimate, OpenRouter's usage.cost is what is charged.
    'icp': {'cap_usd': 0.5, 'max_concurrent': 32, 'max_chars': 4000},
    # the treg bake-off (2026-10-13): `find --source treg` (treg_people.py) and
    # the treg-served email finders (treg_finders.py); unused unless a run asks
    'treg_people': {"vendors": ["harvest", "icypeas", "hunter", "quickenrich", "leadmagic", "dropleads", "leadsforge", "prospeo", "crustdata"], "titles": ["Owner", "Co-Owner", "President", "CEO", "Chief Executive Officer", "COO", "Chief Operating Officer", "CFO", "Chief Financial Officer", "Chief", "Founder", "Co-Founder", "Designated Broker", "Managing Broker", "Broker/Owner", "Broker of Record", "Managing Partner", "Partner", "Managing Member", "Principal", "Director of Operations", "VP of Operations", "Vice President of Operations", "Head of Operations", "Operations Director", "SVP of Operations", "Regional Director of Operations", "Leasing Manager", "Manager of Leasing", "Leasing Team Lead", "Leasing Lead", "Leasing Supervisor", "Leasing Director", "Director of Leasing", "Head of Leasing", "VP Leasing", "VP of Leasing", "Vice President of Leasing", "SVP Leasing", "Regional Leasing", "Leasing Agent", "Leasing Consultant", "Leasing Specialist", "Leasing Professional", "Leasing Associate"], "title_keywords": ["Owner", "President", "CEO", "Chief", "Founder", "Principal", "Partner", "Broker", "Operations", "Leasing", "COO", "CFO"], "gap_levels": ["L4", "L3", "L2"], "gap_titles": {"L4": ["Owner", "President", "CEO", "Founder", "Principal", "Managing Partner", "Broker"], "L3": ["Director of Leasing", "VP of Leasing", "Head of Leasing", "Director of Operations", "VP of Operations", "Head of Operations"], "L2": ["Leasing Manager", "Leasing Director", "Leasing Supervisor"]}, "gap_count": 2, "harvest_pages": 2, "icypeas_size": 50, "hunter_limit": 30, "quickenrich_pages": 2, "leadmagic_limit": 50, "dropleads_limit": 50, "leadsforge_limit": 50, "crustdata_limit": 25, "crustdata_title_field": None, "est_usd_per_account": 0.35, "max_concurrent_accounts": 6},
    'treg_finder_order': ["treg_kitt", "treg_quickenrich", "treg_aiark", "treg_tomba", "treg_dropleads", "treg_prospeo", "treg_findymail", "treg_moltsets", "treg_hunter"],
    'treg_unit_cost_usd': {"treg_kitt_find": 0.005, "treg_quickenrich_find": 0.004834, "treg_aiark_find": 0.005267, "treg_tomba_find": 0.0089, "treg_dropleads_find": 0.018, "treg_prospeo_find": 0.0245, "treg_findymail_find": 0.0198, "treg_moltsets_find": 0.01, "treg_hunter_find": 0.0245, "verify": 0.0015, "catch_all_probe": 0.0015, "treg_people": 0.6},
}

_HERE = os.path.dirname(os.path.abspath(__file__))


def load(path: str | None = None) -> dict:
    """Reads `config.json` next to this module (or `path`, when given),
    merged onto `DEFAULT` so a partial or missing file still yields every
    key a caller might read. `--cap-usd` on the CLI overrides
    `usd_per_run` after this returns — this function never looks at argv.
    A missing file falls back to `DEFAULT`; a file that is there but is
    not valid JSON, or not a JSON object, raises `ValueError` naming it."""
    cfg = copy.deepcopy(DEFAULT)
    target = path or os.path.join(_HERE, 'config.json')
    try:
        with open(target) as f:
            data = json.load(f)
    except OSError:
        return cfg
    except json.JSONDecodeError as e:
        raise ValueError(f'{target}: not valid JSON ({e}); fix the file, the finder '
                         'will not run on its built-in defaults') from None
    if not isinstance(data, dict):
        raise ValueError(f'{target}: not a JSON object ({type(data).__name__})')
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **value}
        else:
            cfg[key] = value
    return cfg
