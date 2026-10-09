"""
Persona labelling for the find path (contract C7 in
context/process/15-process-upgrade-build.md).

Every person a source finds gets one of the five personas (C-suite, Head of
leasing, Head of operations, Leasing manager, Leasing agent) or a reason they
are not a target. The title rules, the exclusion patterns and the title
priority lists live in `personas.json`, so changing who counts as a persona,
or which title goes first, is an edit, not code. The persona names and the
exclusion reasons themselves are a cross-package contract (C1-C7), checked
against the constants below: adding, renaming or dropping one is a code
change here, in reasons.py, in tools/ingest and tools/planner.

Two tiers, rules first:

- `persona_for_title(job_title)` is pure: title rules only, no network, no
  model, no account. The planner and the one-off persona backfill call it
  directly, so it must stay cheap and deterministic.
- `label_records(...)` runs those rules over a source's people and sends only
  what the rules cannot decide to the cheap model: titles no rule reads
  ("unknown"), C-suite titles that carry a company or a bare "partner"
  ("needs_company_check"), and LinkedIn people whose current position is at
  another company. On 2026-10-05 that check was what removed the franchise
  owners and look-alike companies (35 of the 65 false executives); a title
  rule cannot see them. So a check row the model cannot answer is stopped
  `label:unchecked`, never banked on the rule's guess, and `find` leaves its
  account unsearched so the next find asks again.

`python3 -m tools.finder.persona --replay ...` measures both tiers offline on
the stored 2026-10-05 people against the merged truth file.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from ..ingest.ledger import Ledger
from ..ingest.report import now_iso, write_report
from . import config as finder_config
from .budget import Budget
from .model import ModelError, OpenRouterModel, parse_jsonl
from .models import (Account, SourceRecord, linkedin_profile_url, match_name_key, name_key,
                     split_full_name, split_name)
from .reasons import FIND_FLAGS, FIND_REASONS

PERSONA_NAMES = ('C-suite', 'Head of leasing', 'Head of operations', 'Leasing manager',
                 'Leasing agent')
EXCLUSIONS = ('franchise_owner', 'different_company', 'side_business', 'board_or_advisor',
              'title_noise', 'not_current', 'not_target')
MODEL_LABELS = PERSONA_NAMES + EXCLUSIONS
RULE_REASONS = ('rule', 'needs_company_check', 'no_title', 'not_current', 'title_noise',
                'franchise_owner', 'board_or_advisor', 'not_target', 'unknown')

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(_HERE, 'personas.json')
_CACHE: dict[str, dict] = {}


# ------------------------------------------------------------------ config

def _compile(pattern: str, where: str) -> re.Pattern:
    try:
        return re.compile(pattern)
    except re.error as e:
        raise ValueError(f'personas.json: bad pattern in {where}: {pattern!r} ({e})') from e


def load_personas(path: str | None = None) -> dict:
    """Reads and compiles `personas.json` once per path. Raises ValueError when
    the persona names, exclusion reasons or model labels differ from the
    constants above: the ledger vocabulary in reasons.py is keyed on them, so
    a renamed persona must fail loudly, not label people into a void."""
    target = os.path.abspath(path or DEFAULT_PATH)
    if target in _CACHE:
        return _CACHE[target]
    with open(target) as f:
        raw = json.load(f)
    names = tuple(p.get('name') for p in raw.get('personas', []))
    if names != PERSONA_NAMES:
        raise ValueError(f'personas.json: personas {names} != {PERSONA_NAMES}')
    reasons = tuple(e.get('reason') for e in raw.get('exclusions', []))
    if reasons != EXCLUSIONS:
        raise ValueError(f'personas.json: exclusions {reasons} != {EXCLUSIONS}')
    if tuple(raw.get('model_labels', [])) != MODEL_LABELS:
        raise ValueError(f'personas.json: model_labels != {MODEL_LABELS}')

    personas = {}
    for p in raw['personas']:
        name = p['name']
        personas[name] = {
            'level': p['level'],
            'role_type': p['role_type'],
            'include': [(_compile(i['pattern'], f'{name}.include'), bool(i.get('check')))
                        for i in p.get('include', [])],
            # plain fragments, not regexes: a reader of the file that does a
            # substring test (a planner draft did) must rank like we do.
            'priority': [str(x).casefold() for x in p.get('priority', [])],
            'check_vocabulary': frozenset(p.get('check_vocabulary', [])),
            'department_role_types': [(_compile(x, f'{name}.department_role_types'), rt)
                                      for x, rt in p.get('department_role_types', [])],
        }
    compiled = {
        'raw': raw,
        'personas': personas,
        'exclusions': {e['reason']: [_compile(x, e['reason']) for x in e.get('patterns', [])]
                       for e in raw['exclusions']},
        'not_target': [_compile(x, 'not_target_patterns')
                       for x in raw.get('not_target_patterns', [])],
        'other_heads': [_compile(x, 'other_department_heads')
                        for x in raw.get('other_department_heads', [])],
        'tail_tokens': _compile(raw.get('model_tail_tokens') or r'(?!x)x', 'model_tail_tokens'),
    }
    _CACHE[target] = compiled
    return compiled


# ------------------------------------------------------------- title rules

_NON_ALNUM = re.compile(r'[^a-z0-9]+')


def normalise_title(title: str | None) -> str:
    """lowercase; & -> and; everything outside a-z0-9 -> space; collapse."""
    text = (title or '').lower().replace('&', ' and ')
    return ' '.join(_NON_ALNUM.sub(' ', text).split())


def _any(patterns, text: str) -> bool:
    return any(p.search(text) for p in patterns)


def _matches(cfg: dict, persona: str, text: str) -> bool:
    return any(p.search(text) for p, _ in cfg['personas'][persona]['include'])


def persona_for_title(job_title: str) -> tuple[str | None, str]:
    """C7: (persona or None, reason) from the title alone. Order is the logic:
    exclusions that a C-suite word cannot rescue come first, then C-suite
    (which beats board words: 'Chairman & Co-Founder' is C-suite), then the
    heads, with other department heads cut before Head of operations, then
    leasing staff, then not-target titles. A title carrying a C-suite token
    (`model_tail_tokens`) is never stopped by the two not-target lists: it is
    'unknown', so the model reads it (10-05: 'Broker/Manager' and a
    five-word 'Chief ... Officer' were real executives the lists dropped)."""
    cfg = load_personas()
    text = normalise_title(job_title)
    if not text:
        return None, 'no_title'
    for code in ('not_current', 'title_noise', 'franchise_owner'):
        if _any(cfg['exclusions'][code], text):
            return None, code
    csuite = cfg['personas']['C-suite']
    # first matching include wins, so the company-check titles ("business
    # owner", "operating partner") sit above the plain "owner" / "partner".
    for pattern, check in csuite['include']:
        if pattern.search(text):
            extra = set(text.split()) - csuite['check_vocabulary']
            return 'C-suite', 'needs_company_check' if check or extra else 'rule'
    if _any(cfg['exclusions']['board_or_advisor'], text):
        return None, 'board_or_advisor'
    if _matches(cfg, 'Head of leasing', text):
        return 'Head of leasing', 'rule'
    tail = bool(cfg['tail_tokens'].search(text))
    if _any(cfg['other_heads'], text):
        return (None, 'unknown') if tail else (None, 'not_target')
    for persona in ('Head of operations', 'Leasing manager', 'Leasing agent'):
        if _matches(cfg, persona, text):
            return persona, 'rule'
    if not tail and _any(cfg['not_target'], text):
        return None, 'not_target'
    return None, 'unknown'


def _persona_cfg(persona: str) -> dict:
    cfg = load_personas()
    if persona not in cfg['personas']:
        raise ValueError(f'unknown persona {persona!r}')
    return cfg['personas'][persona]


def title_priority(persona: str, job_title: str) -> int:
    """Best-first rank inside a persona (C6): the index of the first priority
    fragment the lowercased title contains, len(list) when none does. The
    planner's best-first pick calls this; the plain-fragment test keeps any
    other reader of the same list in agreement."""
    fragments = _persona_cfg(persona)['priority']
    title = (job_title or '').casefold()
    for i, fragment in enumerate(fragments):
        if fragment in title:
            return i
    return len(fragments)


def level_for(persona: str) -> str:
    return _persona_cfg(persona)['level']


def role_type_for(persona: str, job_title: str) -> str:
    """Attio role_type (C1). C-suite is any department, so a CFO stays a
    C-suite person but routes as Finance; a CEO is Executive / Owner."""
    p = _persona_cfg(persona)
    text = normalise_title(job_title)
    for pattern, role_type in p['department_role_types']:
        if pattern.search(text):
            return role_type
    return p['role_type']


# ---------------------------------------------------------------- model tail

def build_label_system() -> str:
    """The model's instructions, built from personas.json so the model and
    the rules read the same strategy."""
    raw = load_personas()['raw']
    lines = ['You label people found at property management companies with exactly one '
             'outbound persona, or the reason they are not a target.', '',
             'Personas (name | level | who | not included):']
    for p in raw['personas']:
        lines.append(f"- {p['name']} | {p['level']} | {p['who']} | {p.get('not_included') or '-'}")
    lines += ['', 'Exclusions (label | meaning):']
    for e in raw['exclusions']:
        lines.append(f"- {e['reason']} | {e['meaning']}")
    labels = ', '.join(MODEL_LABELS)
    lines += ['', 'Rules:',
              f'- Answer exactly one label from [{labels}] per row.',
              '- rule_guess is what the title rules read. On a rule_guess row either confirm '
              'it or give the exclusion that applies, judging the title against the account '
              'name and domain and the company on the profile.',
              '- A row with no rule_guess: pick the persona the title describes, or the '
              'exclusion that applies.',
              '- When unsure use not_target.', '',
              'Reply with ONLY JSONL, one line per input row, no prose and no code fences:',
              '{"n":0,"label":"C-suite"}']
    return '\n'.join(lines)


def _route(rec: SourceRecord) -> tuple[str, str | None, str, str]:
    """(route, persona, code, detail) from the rules alone. route is 'stop'
    (code = ledger reason), 'keep', 'check' (send with a rule_guess) or
    'unknown' (send with none)."""
    if not (rec.first_name or '').strip() or not (rec.last_name or '').strip():
        return 'stop', None, 'label:no_name', ''
    if rec.source == 'linkedin' and rec.current is False:
        return 'stop', None, 'label:not_current', 'no current position'
    persona, reason = persona_for_title(rec.job_title or '')
    if reason == 'no_title':
        return 'stop', None, 'label:no_title', ''
    if persona is None and reason != 'unknown':
        return 'stop', None, f'label:{reason}', rec.job_title or ''
    if reason == 'unknown':
        return 'unknown', None, 'unknown', ''
    if reason == 'needs_company_check' or rec.company_match is False:
        return 'check', persona, reason, ''
    return 'keep', persona, reason, ''


def _row_key(rec: SourceRecord) -> tuple:
    return (rec.job_title or '', rec.account.domain, rec.profile_company or '', rec.source)


_RETRY = ('model_error', 'no_answer')


def _ask_model(rows: list[dict], *, model, budget, batch_size: int,
               stats: dict) -> tuple[dict[int, str], dict[int, str]]:
    """Sends the distinct rows in batches, then once more for the rows a
    batch lost (one 429 or timeout, or a row left out of the JSONL), since
    an unanswered row now costs its account a re-search. Returns (answers,
    why_unanswered), both keyed by row index. Never raises: a tail that can
    fail the run is worse than one that leaves a row unanswered."""
    answers: dict[int, str] = {}
    why: dict[int, str] = {}
    _send(list(range(len(rows))), rows, answers, why, model=model, budget=budget,
          batch_size=batch_size, stats=stats)
    retry = [i for i in range(len(rows)) if why.get(i) in _RETRY]
    if retry:
        stats['retried'] = len(retry)
        for i in retry:
            why.pop(i)
        _send(retry, rows, answers, why, model=model, budget=budget,
              batch_size=batch_size, stats=stats)
    return answers, why


def _send(indices: list[int], rows: list[dict], answers: dict, why: dict, *, model, budget,
          batch_size: int, stats: dict) -> None:
    """One pass over `indices` in batches; fills `answers` and `why` in place."""
    system = None
    for start in range(0, len(indices), batch_size):
        batch = indices[start:start + batch_size]
        if model is None or not model.available():
            why.update({i: 'no_model' for i in batch})
            continue
        # Never gated on the cap, only charged (2026-10-09 reach leak): a row
        # costs about $0.00005, but the LinkedIn pulls before it overrun their
        # estimate, so at a $0.20 account cap the gate refused the rows and
        # 91 people stopped label:unchecked / label:unclassified (b8-b11).
        system = system or build_label_system()
        user = 'TASK: label_personas\n' + '\n'.join(
            json.dumps({'n': j, **rows[i]}) for j, i in enumerate(batch))
        stats['batches'] += 1
        try:
            text, usd = model.chat(system, user)
        except ModelError:
            why.update({i: 'model_error' for i in batch})
            continue
        stats['rows_sent'] += len(batch)
        if budget is not None:
            budget.charge('llm_persona', len(batch), usd=usd)
            spent = usd if usd is not None else budget.estimate('llm_persona', len(batch))
        else:
            spent = usd or 0.0
        stats['usd'] = round(stats['usd'] + spent, 6)
        for reply in parse_jsonl(text):
            j, label = reply.get('n'), reply.get('label')
            if isinstance(j, int) and not isinstance(j, bool) and 0 <= j < len(batch) \
                    and label in MODEL_LABELS:
                answers[batch[j]] = label
        why.update({i: 'no_answer' for i in batch if i not in answers})


def _set(rec: SourceRecord, persona, reason, source) -> None:
    rec.persona, rec.persona_reason, rec.persona_source = persona, reason, source


def label_records(records: list[SourceRecord], stage, *, model=None,
                  budget: Budget | None = None, config: dict | None = None,
                  model_stats: dict | None = None,
                  account_texts: dict[str, str] | None = None) -> list[SourceRecord]:
    """The `label` station: every record arrives, each is kept with a persona
    or stopped with a declared reason. Returns the kept records in input
    order. Sets persona / persona_reason / persona_source on every record.

    A row the model had to read but did not answer (no model, an error, no
    reply) fails closed: a check row stops `label:unchecked`, an unknown
    row `label:unclassified`, and `model_stats['unanswered']` counts them per
    account domain so `find` leaves that account unsearched.

    `account_texts` ({domain: text}) is what the model reads as the account,
    from `identity.label_account_text` (C9): the site's own name rides along
    when the Attio name is a building or parent brand. Without it the model
    reads "<name> (<domain>)"."""
    cfg = config if config is not None else finder_config.load()
    batch_size = max(1, int((cfg.get('persona_model') or {}).get('batch', 40)))
    stats = {'rows_sent': 0, 'distinct_rows': 0, 'batches': 0, 'answered': 0,
             'retried': 0, 'usd': 0.0, 'skipped': {}, 'unanswered': {}}
    stage.arrive(records)

    routes = {}
    rows: list[dict] = []
    row_of: dict[tuple, int] = {}
    for rec in records:
        route = _route(rec)
        routes[id(rec)] = route
        if route[0] not in ('check', 'unknown'):
            continue
        key = _row_key(rec)
        if key not in row_of:
            row_of[key] = len(rows)
            account = rec.account
            text = (account_texts or {}).get(account.domain) or f'{account.name} ({account.domain})'
            rows.append({'title': rec.job_title or '', 'company_on_profile': rec.profile_company,
                         'account': text, 'source': rec.source,
                         'rule_guess': route[1]})
    stats['distinct_rows'] = len(rows)
    answers, why = _ask_model(rows, model=model, budget=budget, batch_size=batch_size,
                              stats=stats) if rows else ({}, {})
    stats['answered'] = len(answers)
    for reason in why.values():
        stats['skipped'][reason] = stats['skipped'].get(reason, 0) + 1

    def unanswered(rec: SourceRecord) -> None:
        domain = rec.account.domain
        stats['unanswered'][domain] = stats['unanswered'].get(domain, 0) + 1

    kept = []
    for rec in records:
        route, persona, code, detail = routes[id(rec)]
        if route == 'stop':
            _set(rec, None, code, 'rule')
            stage.stop(rec, code, detail)
            continue
        if route == 'keep':
            _set(rec, persona, code, 'rule')
            stage.pass_on(rec)
            kept.append(rec)
            continue
        i = row_of[_row_key(rec)]
        answer = answers.get(i)
        if route == 'check':
            if rec.company_match is False:
                stage.flag(rec, 'label:company_mismatch', rec.profile_company or '')
            if answer == persona:
                _set(rec, persona, code, 'model')
                stage.flag(rec, 'label:model', 'confirmed')
            elif answer in EXCLUSIONS:
                _set(rec, None, f'label:{answer}', 'model')
                stage.stop(rec, f'label:{answer}', 'model')
                continue
            elif answer is not None:
                _set(rec, persona, code, 'rule')
                stage.flag(rec, 'label:model_disagreed', answer)
            else:
                # the rule's guess is exactly what the check exists to
                # overrule (franchise owners, look-alike firms): never bank it
                _set(rec, None, 'label:unchecked', 'rule')
                stage.stop(rec, 'label:unchecked', why.get(i, 'no_answer'))
                unanswered(rec)
                continue
            stage.pass_on(rec)
            kept.append(rec)
            continue
        # unknown: the model is the only thing that can name a persona
        if answer in PERSONA_NAMES:
            _set(rec, answer, 'unknown', 'model')
            stage.flag(rec, 'label:model', answer)
            stage.pass_on(rec)
            kept.append(rec)
        elif answer in EXCLUSIONS:
            _set(rec, None, f'label:{answer}', 'model')
            stage.stop(rec, f'label:{answer}', 'model')
        else:
            _set(rec, None, 'label:unclassified', 'rule')
            stage.stop(rec, 'label:unclassified', why.get(i, 'no_answer'))
            unanswered(rec)

    if model_stats is not None:
        model_stats.update(stats)
    return kept


# ------------------------------------------------------------------ replay

def _account(record_id, domain, linkedin=None) -> Account:
    return Account(record_id=record_id or '', name=domain, domain=domain,
                   linkedin=linkedin or None, employee_range=None, sub_niche=[],
                   sweep_state=None, catch_all=None, email_convention=None)


def load_replay(linkedin_path: str, website_path: str) -> tuple[list[SourceRecord], int]:
    """The stored deep-linkedin and deep-website people as SourceRecords.
    Reads only name, title, profile URL and page URL: is_executive, is_vp,
    seniority_label and email are the old agent's answers and would make the
    replay grade itself. Returns (records, duplicates dropped)."""
    with open(linkedin_path) as f:
        linkedin = json.load(f)
    with open(website_path) as f:
        website = json.load(f)
    accounts: dict[str, Account] = {}
    records: list[SourceRecord] = []
    seen: set[str] = set()
    dupes = 0

    def account_for(a: dict) -> Account:
        domain = a['domain']
        if domain not in accounts:
            accounts[domain] = _account(a.get('record_id'), domain, a.get('company_linkedin'))
        return accounts[domain]

    def add(rec: SourceRecord) -> None:
        nonlocal dupes
        if rec.ledger_id in seen:
            dupes += 1
            return
        seen.add(rec.ledger_id)
        records.append(rec)

    for a in linkedin.get('accounts', []):
        account = account_for(a)
        for i, p in enumerate(a.get('people', [])):
            first, last = split_name(p.get('first_name'), p.get('last_name'))
            url, urn = linkedin_profile_url(p.get('linkedin_url'))
            add(SourceRecord(account=account, source='linkedin', first_name=first,
                             last_name=last, job_title=p.get('title'), linkedin=url, urn=urn,
                             company_match=None, current=True, seq=i))
    for a in website.get('accounts', []):
        account = account_for(a)
        for i, p in enumerate(a.get('people', [])):
            first, last = split_full_name(p.get('name'))
            add(SourceRecord(account=account, source='website', first_name=first,
                             last_name=last, job_title=p.get('title'),
                             page_url=p.get('page_url'), seq=i))
    return records, dupes


def load_truth(merged_path: str) -> tuple[dict[tuple, dict], dict[tuple, dict]]:
    """(truth, excluded): executives the linkedin (A) or website (B) source
    found, and the merged file's excluded people, both keyed (domain, name_key)."""
    with open(merged_path) as f:
        merged = json.load(f)
    truth, excluded = {}, {}
    for a in merged.get('accounts', []):
        for e in a.get('executives', []):
            if set(e.get('sources') or []) & {'A', 'B'}:
                truth[(a['domain'], name_key(*split_full_name(e.get('name'))))] = e
        for x in a.get('excluded', []):
            excluded[(a['domain'], name_key(*split_full_name(x.get('name'))))] = x
    return truth, excluded


def _ratio(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def _matcher(keys):
    """Maps a (domain, name_key) to the one key in `keys` that is the same
    person, or None, by `models.match_name_key` within the domain (the same
    rule merge uses to join a team page to a LinkedIn profile)."""
    by_domain: dict[str, list[str]] = {}
    for domain, key in keys:
        by_domain.setdefault(domain, []).append(key)

    def match(dk: tuple):
        domain, key = dk
        found, _tier = match_name_key(key, by_domain.get(domain, []))
        return (domain, found) if found is not None else None
    return match


def _people(records: list[SourceRecord], canon: dict, key: tuple) -> list[dict]:
    return [{'source': r.source, 'title': r.job_title,
             'label': r.persona or r.persona_reason}
            for r in records if canon[r.ledger_id] == key]


def replay(linkedin_path: str, website_path: str, merged_path: str, *, model=None,
           cap_usd: float = 1.0, label: str = 'persona-replay',
           runs_dir: str | None = None) -> tuple[int, dict]:
    """Labels the stored people offline and scores executive recall and
    precision against the merged truth. A person is one (domain, name) after
    the scoring matcher, so the same executive found by both sources counts
    once. Returns (exit code, report)."""
    started = now_iso()
    cfg = finder_config.load()
    records, dupes = load_replay(linkedin_path, website_path)
    truth, excluded = load_truth(merged_path)
    to_truth, to_excluded = _matcher(truth), _matcher(excluded)
    canon = {r.ledger_id: to_truth((r.account.domain, r.key)) or (r.account.domain, r.key)
             for r in records}

    rules_pred = {canon[r.ledger_id] for r in records if _route(r)[1] == 'C-suite'}

    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('label', input='replay')
    budget = Budget(cap_usd, cfg.get('unit_cost_usd', {}))
    stats: dict = {}
    kept = label_records(records, stage, model=model, budget=budget, config=cfg,
                         model_stats=stats)
    predicted = {canon[r.ledger_id] for r in kept if r.persona == 'C-suite'}

    hits = predicted & set(truth)
    rules_hits = rules_pred & set(truth)
    misses = [{'domain': k[0], 'name': truth[k].get('name'), 'truth_title': truth[k].get('title'),
               'records': _people(records, canon, k)} for k in sorted(set(truth) - predicted)]
    false_positives = []
    for k in sorted(predicted - set(truth)):
        ex = excluded.get(to_excluded(k)) if to_excluded(k) else None
        people = _people(records, canon, k)
        name = next((r.full_name for r in records if canon[r.ledger_id] == k), None)
        false_positives.append({'domain': k[0], 'name': name, 'records': people,
                                'merged_excluded': (ex or {}).get('reason')})
    metrics = {
        'records': len(records), 'duplicate_records': dupes,
        'truth': len(truth), 'predicted': len(predicted), 'hits': len(hits),
        'exec_recall': _ratio(len(hits), len(truth)),
        'precision': _ratio(len(hits), len(predicted)),
        'rules_predicted': len(rules_pred), 'rules_hits': len(rules_hits),
        'rules_recall': _ratio(len(rules_hits), len(truth)),
        'rules_precision': _ratio(len(rules_hits), len(rules_pred)),
        # misses no title rule could ever catch: every source record of the
        # person is untitled (the stored 10-05 pull B returned names only)
        'misses_without_title': sum(1 for m in misses
                                    if not any((r['title'] or '').strip() for r in m['records'])),
        'model': stats, 'usd': round(budget.spent_usd, 6),
    }

    path, report = write_report(tool='finder', label=label, ledger=ledger, started=started,
                                ended=now_iso(), cost={'llm_usd': round(budget.spent_usd, 6)},
                                applied=False, directory=runs_dir,
                                extra={'metrics': metrics, 'misses': misses,
                                       'false_positives': false_positives})
    _print(metrics, misses, false_positives, path)
    ok = ledger.balanced() and path is not None
    if not ok:
        print(ledger.render(), file=sys.stderr)
    return (0 if ok else 1), report


def _print(metrics: dict, misses: list, fps: list, path) -> None:
    m = metrics
    print(f"truth {m['truth']}  predicted {m['predicted']}  hits {m['hits']}  "
          f"exec recall {m['exec_recall']:.1%}  precision {m['precision']:.1%}")
    print(f"rules only: predicted {m['rules_predicted']}  hits {m['rules_hits']}  "
          f"recall {m['rules_recall']:.1%}  precision {m['rules_precision']:.1%}")
    s = m['model']
    print(f"model tail: rows sent {s.get('rows_sent', 0)} of {s.get('distinct_rows', 0)}  "
          f"batches {s.get('batches', 0)}  answered {s.get('answered', 0)}  "
          f"usd {m['usd']}  skipped {s.get('skipped')}")
    print(f"records {m['records']}  duplicate records dropped {m['duplicate_records']}  "
          f"misses with no title in any source {m['misses_without_title']}")
    print(f'-- misses ({len(misses)}) --')
    for x in misses:
        seen = '; '.join(f"{r['source']}: {r['title']} -> {r['label']}" for r in x['records'])
        print(f"  {x['domain']}  {x['truth_title']}  [{seen or 'not in sources'}]")
    print(f'-- false positives ({len(fps)}) --')
    for x in fps:
        seen = '; '.join(f"{r['source']}: {r['title']}" for r in x['records'])
        print(f"  {x['domain']}  [{seen}]  merged: {x['merged_excluded'] or '-'}")
    print(f'report: {path}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder.persona')
    parser.add_argument('--replay', nargs=2, metavar=('LINKEDIN_JSON', 'WEBSITE_JSON'),
                        required=True)
    parser.add_argument('--truth', required=True, metavar='MERGED_JSON')
    parser.add_argument('--cap-usd', type=float, default=1.0)
    parser.add_argument('--no-model', action='store_true')
    parser.add_argument('--label', default='persona-replay')
    parser.add_argument('--runs-dir', default=None)
    args = parser.parse_args(argv)
    model = None if args.no_model else OpenRouterModel()
    code, _ = replay(args.replay[0], args.replay[1], args.truth, model=model,
                     cap_usd=args.cap_usd, label=args.label, runs_dir=args.runs_dir)
    return code


if __name__ == '__main__':
    sys.exit(main())
