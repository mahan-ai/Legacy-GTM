"""
Fixture tests for the four model-facing judgment stages (WP7 unit B):
angles, identify, tier, write, judge. No network, no writes outside
tempfile.TemporaryDirectory(), same check/FAILURES idiom as
tools/ingest/test_ledger.py:

    python3 -m tools.research.test_judgment

Every stage's `prepare`/`ingest` is exercised through the real ledger
(`reasons.ledger()`), never a stand-in, so a fixture failing here is the
rule being wrong, not the test double.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from collections import Counter

from ..ingest.ledger import LedgerError
from . import identify, judge, tier, write
from .angles import ANGLE_FITS, ANGLES, assign_angles
from .judge import EM_DASH, company_tokens, opener_key, regex_judge
from .reasons import ledger as new_ledger

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, got) -> None:
    check(label, bool(got), True)


# ----------------------------------------------------------------- fixtures

class _FakeRunDir:
    """Real filesystem paths under a tempdir — `prepare()` genuinely writes
    prompt files, so this can't be a pure in-memory stand-in. Carries only
    what `identify`/`write`/`judge` touch: `prompt_path`, `response_path`,
    `pack_path`."""

    def __init__(self, root: str):
        self.root = root
        self.run_id = 'test-run'
        self.label = 'test-run'

    def prompt_path(self, stage: str, n: int) -> str:
        return os.path.join(self.root, 'prompts', f'{stage}-{n:02d}.md')

    def response_path(self, stage: str, n: int) -> str:
        return os.path.join(self.root, 'responses', f'{stage}-{n:02d}.json')

    def pack_path(self, key: str) -> str:
        return os.path.join(self.root, 'packs', f'{key}.json')


def _entry(*, status: str, name='Test Person', title='CEO', company='Acme Co',
           domain='acme.com', city='Boston', **overrides) -> dict:
    """Matches `intake._fresh_person_entry`'s exact shape: person facts
    (name/title/company/city/domain/...) nested under `entry['person']`,
    the research-pipeline fields (status/identity/artifact/tier/angle/hook/
    evidence/topic) at the top level. `identify.py`/`write.py`/`judge.py`
    read both layers, so a fixture that only wrote a flat dict would pass
    against a bug and miss it."""
    base = {
        'person': {
            'key': '', 'name': name, 'company': company, 'domain': domain,
            'title': title, 'city': city, 'email': '', 'record_id': '',
            'lane': '', 'hook_status': '', 'target_level': '',
        },
        'status': status,
        'stop': {'stage': '', 'reason': '', 'detail': ''},
        'pack': '',
        'identity': '',
        'artifact': {'url': '', 'kind': '', 'title': '', 'published': '',
                     'what': '', 'theme': '', 'provenance': ''},
        'tier': '', 'angle': '', 'hook': '', 'evidence': '', 'topic': '',
        'judge': {'findings': [], 'verdict': '', 'rewritten': False},
    }
    base.update(overrides)
    return base


def _state(people: dict) -> dict:
    return {'people': people, 'batches': {}, 'dig_list': [], 'cost': {}}


def _prompt_text(path: str) -> str:
    with open(path) as f:
        return f.read()


# =================================================================== ANGLES

def test_angles() -> None:
    # ANG-1: mixed artifact kinds, no `taken` — every person gets a distinct
    # angle, the scarcest kind ('none', fits only 'chatgpt') is resolved
    # first and does not lose its one option to a less-constrained person.
    people = [
        ('a_none', 'none'),
        ('b_award', 'award'),
        ('c_video', 'video'),
        ('d_about', 'about'),
    ]
    result = assign_angles(people)
    check("ANG-1: everyone gets a non-empty angle",
          all(result.values()), True)
    check("ANG-1: angles are distinct",
          len(set(result.values())), len(result))
    for key, kind in people:
        angle = result[key]
        check(f"ANG-1: {key}'s angle fits its kind", kind in ANGLE_FITS[angle], True)
    check("ANG-1: the scarce 'none' person got the only angle that fits it",
          result['a_none'], 'chatgpt')

    # ANG-2 (contract changed 2026-10-12, 10-09's write:no_angle drops): a
    # person left with no FREE fitting angle reuses the least-used fitting
    # one instead of mapping to ''; '' only when no angle fits the kind at
    # all, and an avoided angle is never reused. Two people tied for
    # scarcest: key order breaks the tie, the second reuses the only fit.
    tied = [('a_none1', 'none'), ('b_none2', 'none')]
    result2 = assign_angles(tied)
    check("ANG-2: scarcest-by-key-order wins the only fit",
          result2['a_none1'], 'chatgpt')
    check("ANG-2: the loser reuses the only fit, never ''", result2['b_none2'], 'chatgpt')

    result3 = assign_angles([('c_none', 'none')], taken=frozenset({'chatgpt'}))
    check("ANG-2: a `taken` sole fit is reused rather than dropped",
          result3['c_none'], 'chatgpt')
    check("ANG-2: '' only when no angle fits the kind at all",
          assign_angles([('d_odd', 'webinar')]), {'d_odd': ''})
    check("ANG-2: an avoided angle is never reused",
          assign_angles([('e1', 'none'), ('e2', 'none')],
                        avoid={'e2': frozenset({'chatgpt'})})['e2'], '')

    # every ANGLES string is used at least once across ANGLE_FITS (sanity:
    # the catalog and the fit table were not typo'd out of sync)
    check("ANG-2: ANGLE_FITS covers every angle", set(ANGLE_FITS), set(ANGLES))

    # plan-spec ANG-2: three people all of kind 'podcast', with every angle
    # ANGLE_FITS lists for 'podcast' EXCEPT one already in `taken` — so
    # exactly one of the three gets a fresh angle and the other two reuse
    # (before 2026-10-12 they exhausted to ''). (ANGLE_FITS['podcast'] is
    # {chatgpt, looking for guests, listened to a podcast, watched a video}
    # — four fits, not three — so taking three of the four leaves exactly
    # one free slot; this fixture
    # computes the taken set from ANGLE_FITS itself rather than
    # hardcoding three literal strings, so it stays correct if that fit
    # table ever grows.)
    podcast_fits = sorted(a for a in ANGLES if 'podcast' in ANGLE_FITS[a])
    check("ANG-2 setup: sanity — kind 'podcast' has at least 2 fitting angles",
          len(podcast_fits) >= 2, True)
    taken_podcast = frozenset(podcast_fits[:-1])  # every fit but the last
    three_podcast = [('x1_podcast', 'podcast'), ('x2_podcast', 'podcast'),
                      ('x3_podcast', 'podcast')]
    result4 = assign_angles(three_podcast, taken=taken_podcast)
    check("ANG-2 plan scenario: all three get an angle (reuse, never '')",
          all(result4.values()), True)
    check("ANG-2 plan scenario: the first by key gets the one fit not in taken",
          result4['x1_podcast'], podcast_fits[-1])
    check("ANG-2 plan scenario: every angle fits 'podcast'",
          all('podcast' in ANGLE_FITS.get(a, ()) for a in result4.values()), True)
    check("ANG-2 plan scenario: the two reusers spread over different angles",
          result4['x2_podcast'] != result4['x3_podcast'], True)

    # ANG-3: reuse is least-used first. Nine people on four fitting angles
    # (kind 'linkedin', chatgpt avoided): the first four are distinct and
    # no angle is used more than ceil(9/4) = 3 times.
    nine = [(f'n{i}', 'linkedin') for i in range(9)]
    result5 = assign_angles(nine, avoid={k: frozenset({'chatgpt'}) for k, _ in nine})
    counts = sorted(Counter(result5.values()).values(), reverse=True)
    check("ANG-3: nine people, four fits: every person gets an angle", all(result5.values()), True)
    check("ANG-3: the reuse is spread evenly (3/2/2/2)", counts, [3, 2, 2, 2])
    check("ANG-3: the first four by key are distinct",
          len({result5[f'n{i}'] for i in range(4)}), 4)


# ================================================================== IDENTIFY

def test_identify() -> None:
    with tempfile.TemporaryDirectory() as td:
        run = _FakeRunDir(td)

        # IDE-1: full round trip — prepare() writes a well-formed prompt,
        # ingest() with a 'confirmed' identity passes the row and stores the
        # artifact.
        people = {
            'ide1@x.com': _entry(status='researched', name='Ada Lovelace',
                                  title='CEO', company='Acme Co', domain='acme.com',
                                  city='Boston'),
        }
        state = _state(people)
        paths = identify.prepare(run, state, batch_size=10)
        check("IDE-1: prepare wrote one prompt file", len(paths), 1)
        text = _prompt_text(paths[0])
        idx_skill = text.find('.claude/skills/outreach-hooks/SKILL.md')
        idx_person = text.find('ide1@x.com')
        idx_schema = text.find('"stage":"identify"')
        idx_write_line = text.find('Write that JSON file and nothing else.')
        idx_resp_path = text.find(run.response_path('identify', 1))
        check("IDE-1: skills instruction present", idx_skill >= 0, True)
        check("IDE-1: skills instruction references human-copy too",
              'human-copy/SKILL.md' in text, True)
        # one copy of the skills for both batch systems: the repo's, never the
        # laptop-only ~/.claude path a Cursor VM does not have (2026-10-15)
        check("IDE-1: skills path is the repo copy, not ~/.claude",
              '~/.claude' not in text and '.claude/skills/human-copy/SKILL.md (repo root)' in text, True)
        check("IDE-1: identify, write and judge share one skills line",
              identify.SKILLS_INSTRUCTION is write.SKILLS_INSTRUCTION is judge.SKILLS_INSTRUCTION, True)
        check("IDE-1: order is instruction < person block < schema < response path < closing line",
              idx_skill < idx_person < idx_schema < idx_resp_path < idx_write_line, True)
        check("IDE-1: prompt carries the person's real name (nested 'person' dict read correctly)",
              'Ada Lovelace' in text, True)
        check("IDE-1: prompt carries an explicit count assertion (the batch-4 81 KB defect)",
              'This batch has 1 people' in text and 'exactly 1 entries' in text, True)
        check("IDE-1: default batch_size is 5, not 10 (the same defect)",
              identify.prepare.__kwdefaults__['batch_size'], 5)

        lg = new_ledger()
        stage = lg.stage('identify')
        response = [{
            'stage': 'identify', 'batch': 1,
            'people': [{
                'key': 'ide1@x.com', 'identity': 'confirmed',
                'company_matches': True, 'city_matches': True, 'title_matches': True,
                'artifact': {'url': 'https://ex.com/a', 'kind': 'news', 'title': 'A piece',
                             'published': '2026-01-01', 'what': 'did a thing',
                             'theme': 'general theme', 'provenance': 'a trade piece'},
                'notes': '',
            }],
        }]
        summary = identify.ingest(run, state, response, stage)
        stage.balance()
        check("IDE-1: passed", summary['passed'], 1)
        check("IDE-1: status becomes identified", people['ide1@x.com']['status'], 'identified')
        check("IDE-1: artifact stored", people['ide1@x.com']['artifact']['kind'], 'news')

        # IDE-2: identity 'collision' stops.
        state2 = _state({'ide2@x.com': _entry(status='researched')})
        state2['batches'] = {'identify': [['ide2@x.com']]}
        stage2 = new_ledger().stage('identify')
        r2 = [{'people': [{'key': 'ide2@x.com', 'identity': 'collision',
                            'artifact': {'kind': 'news'}}]}]
        identify.ingest(run, state2, r2, stage2)
        reasons2 = {s['reason'] for s in stage2.to_dict()['stopped']}
        check("IDE-2: collision stops with identify:collision",
              'identify:collision' in reasons2, True)

        # IDE-3: identity 'unknown' (anything but confirmed/collision) stops
        # with identify:no_match.
        state3 = _state({'ide3@x.com': _entry(status='researched')})
        state3['batches'] = {'identify': [['ide3@x.com']]}
        stage3 = new_ledger().stage('identify')
        r3 = [{'people': [{'key': 'ide3@x.com', 'identity': 'unknown',
                            'artifact': {'kind': 'news'}}]}]
        identify.ingest(run, state3, r3, stage3)
        reasons3 = {s['reason'] for s in stage3.to_dict()['stopped']}
        check("IDE-3: unknown identity stops with identify:no_match",
              'identify:no_match' in reasons3, True)

        # IDE-4: confirmed but title_matches False -> passes, flagged
        # identify:stale_title (the batch-3 defect).
        state4 = _state({'ide4@x.com': _entry(status='researched')})
        state4['batches'] = {'identify': [['ide4@x.com']]}
        stage4 = new_ledger().stage('identify')
        r4 = [{'people': [{'key': 'ide4@x.com', 'identity': 'confirmed',
                            'title_matches': False,
                            'artifact': {'kind': 'news'}}]}]
        s4 = identify.ingest(run, state4, r4, stage4)
        flags4 = {f['reason'] for f in stage4.to_dict()['flags']}
        check("IDE-4: passes despite stale title", s4['passed'], 1)
        check("IDE-4: flagged identify:stale_title", 'identify:stale_title' in flags4, True)

        # IDE-5: confirmed but artifact.kind == 'none' -> passes, flagged
        # identify:no_artifact.
        state5 = _state({'ide5@x.com': _entry(status='researched')})
        state5['batches'] = {'identify': [['ide5@x.com']]}
        stage5 = new_ledger().stage('identify')
        r5 = [{'people': [{'key': 'ide5@x.com', 'identity': 'confirmed',
                            'title_matches': True,
                            'artifact': {'kind': 'none'}}]}]
        s5 = identify.ingest(run, state5, r5, stage5)
        flags5 = {f['reason'] for f in stage5.to_dict()['flags']}
        check("IDE-5: passes with no artifact", s5['passed'], 1)
        check("IDE-5: flagged identify:no_artifact", 'identify:no_artifact' in flags5, True)

        # IDE-6: a response that isn't a dict-with-people-list stops every
        # key of that batch with identify:unparseable_response.
        state6 = _state({
            'ide6a@x.com': _entry(status='researched'),
            'ide6b@x.com': _entry(status='researched'),
        })
        state6['batches'] = {'identify': [['ide6a@x.com', 'ide6b@x.com']]}
        stage6 = new_ledger().stage('identify')
        s6 = identify.ingest(run, state6, ['not a dict'], stage6)
        reasons6 = {s['reason'] for s in stage6.to_dict()['stopped']}
        check("IDE-6: both keys stop unparseable_response",
              s6['stopped'], 2)
        check("IDE-6: reason is identify:unparseable_response",
              reasons6, {'identify:unparseable_response'})

        # IDE-7: a key present in the batch but absent from the response
        # stops with identify:not_in_response.
        state7 = _state({'ide7@x.com': _entry(status='researched')})
        state7['batches'] = {'identify': [['ide7@x.com']]}
        stage7 = new_ledger().stage('identify')
        r7 = [{'people': []}]
        identify.ingest(run, state7, r7, stage7)
        reasons7 = {s['reason'] for s in stage7.to_dict()['stopped']}
        check("IDE-7: missing key stops identify:not_in_response",
              'identify:not_in_response' in reasons7, True)

        # IDE-8: a response that structurally parses but returns FEWER
        # people than the batch sent stops the WHOLE batch with
        # identify:not_in_response, even for the key(s) that DID come back
        # with a well-formed row — partial credit on a short response is
        # exactly the "silently dropped one person, reported success"
        # defect (tools/research/runs/2026-09-15-batch-4-acc).
        state8 = _state({
            'ide8a@x.com': _entry(status='researched'),
            'ide8b@x.com': _entry(status='researched'),
        })
        state8['batches'] = {'identify': [['ide8a@x.com', 'ide8b@x.com']]}
        stage8 = new_ledger().stage('identify')
        r8 = [{'people': [{'key': 'ide8a@x.com', 'identity': 'confirmed',
                            'artifact': {'kind': 'news'}}]}]  # only 1 of 2
        s8 = identify.ingest(run, state8, r8, stage8)
        stage8.balance()
        reasons8 = {s['id']: s['reason'] for s in stage8.to_dict()['stopped']}
        check("IDE-8: both keys stop, not just the missing one", s8['stopped'], 2)
        check("IDE-8: the present-but-short-batch key stops too",
              reasons8.get('ide8a@x.com'), 'identify:not_in_response')
        check("IDE-8: the actually-missing key stops too",
              reasons8.get('ide8b@x.com'), 'identify:not_in_response')


# ====================================================================== TIER

def test_tier() -> None:
    # TIE-1: tier_for is pure — confirmed identity with a real artifact is
    # podcast; no artifact, or an unconfirmed identity, is mentorship (a
    # person can never be promoted without a confirmed identity).
    check("TIE-1: confirmed + real artifact -> podcast",
          tier.tier_for({'identity': 'confirmed', 'artifact': {'kind': 'news'}}), 'podcast')
    check("TIE-1: confirmed + no artifact -> mentorship",
          tier.tier_for({'identity': 'confirmed', 'artifact': {'kind': 'none'}}), 'mentorship')
    check("TIE-1: unconfirmed identity with a kind never promotes",
          tier.tier_for({'identity': 'unknown', 'artifact': {'kind': 'news'}}), 'mentorship')
    check("TIE-1: missing artifact dict entirely -> mentorship",
          tier.tier_for({'identity': 'confirmed'}), 'mentorship')

    # TIE-2: balance_lanes moves only the weakest surplus down — weak kind
    # first, then oldest `published` within the same rank, then key.
    entries = [
        ('e1_strong_recent', {'identity': 'confirmed',
                               'artifact': {'kind': 'award', 'published': '2026-01-01'}}),
        ('e2_weak', {'identity': 'confirmed',
                     'artifact': {'kind': 'linkedin', 'published': '2026-05-01'}}),
        ('e3_strong_old', {'identity': 'confirmed',
                            'artifact': {'kind': 'news', 'published': '2020-01-01'}}),
    ]
    # n=3 -> podcast_cap = (3+1)//2 = 2; all three start podcast; surplus 1.
    tiers = tier.balance_lanes(entries)
    check("TIE-2: exactly one moved down", list(tiers.values()).count('mentorship'), 1)
    check("TIE-2: the weak-kind entry is the one moved, not a strong one",
          tiers['e2_weak'], 'mentorship')
    check("TIE-2: strong entries stay podcast",
          (tiers['e1_strong_recent'], tiers['e3_strong_old']), ('podcast', 'podcast'))

    # tie on rank and published -> key breaks the tie; the higher key is
    # the surplus that moves.
    tied_entries = [
        ('f_first', {'identity': 'confirmed',
                     'artifact': {'kind': 'linkedin', 'published': '2026-01-01'}}),
        ('g_second', {'identity': 'confirmed',
                      'artifact': {'kind': 'linkedin', 'published': '2026-01-01'}}),
    ]
    # n=2 -> cap=1, surplus=1.
    tied_tiers = tier.balance_lanes(tied_entries)
    check("TIE-2: a full rank+published tie breaks on key (higher key moves)",
          tied_tiers['g_second'], 'mentorship')
    check("TIE-2: the lower key survives the tie", tied_tiers['f_first'], 'podcast')

    # TIE-3: `tier()` runs the ledger stage — never stops a row (REASONS is
    # empty), flags the moved person, sets status 'tiered'.
    state = _state({
        'e1_strong_recent': _entry(status='identified', identity='confirmed',
                                    artifact={'kind': 'award', 'published': '2026-01-01'}),
        'e2_weak': _entry(status='identified', identity='confirmed',
                           artifact={'kind': 'linkedin', 'published': '2026-05-01'}),
        'e3_strong_old': _entry(status='identified', identity='confirmed',
                                 artifact={'kind': 'news', 'published': '2020-01-01'}),
    })
    stage = new_ledger().stage('tier')
    result = tier.tier(state, stage)
    stage.balance()
    check("TIE-3: never stops a row", len(stage.to_dict()['stopped']), 0)
    check("TIE-3: all three arrived and passed",
          stage.to_dict()['arrived'], 3)
    check("TIE-3: all three passed",
          stage.to_dict()['passed'], 3)
    check("TIE-3: status becomes tiered for everyone",
          all(v['status'] == 'tiered' for v in state['people'].values()), True)
    check("TIE-3: the moved person is flagged tier:moved_to_mentorship",
          any(f['id'] == 'e2_weak' and f['reason'] == 'tier:moved_to_mentorship'
              for f in stage.to_dict()['flags']),
          True)
    check("TIE-3: return value matches state's stored tier",
          {k: v['tier'] for k, v in state['people'].items()}, result)


# ===================================================================== WRITE

def test_write() -> None:
    with tempfile.TemporaryDirectory() as td:
        run = _FakeRunDir(td)

        # WRI-1: happy path — prepare() assigns an angle, ingest() with a
        # real hook passes and stores hook/evidence/topic; the tool's own
        # angle wins even if the model response disagrees.
        people = {
            'wri1@x.com': _entry(status='tiered', name='Jamie Rivera', title='CEO',
                                  tier='podcast', artifact={'kind': 'news'}),
        }
        state = _state(people)
        paths = write.prepare(run, state, batch_size=10)
        check("WRI-1: prepare wrote one prompt", len(paths), 1)
        assigned_angle = people['wri1@x.com']['angle']
        check("WRI-1: an angle was assigned before writing", bool(assigned_angle), True)
        text = _prompt_text(paths[0])
        check("WRI-1: prompt never names the company (write must never do so)",
              'Acme' in text, False)
        check("WRI-1: prompt carries the assigned angle", assigned_angle in text, True)
        check("WRI-1: prompt carries an explicit count assertion",
              'This batch has 1 people' in text and 'exactly 1 entries' in text, True)

        stage = new_ledger().stage('write')
        response = [{'people': [{
            'key': 'wri1@x.com', 'angle': 'a disagreeing angle the model made up',
            'hook': 'was reading up on a trade piece. would love you on my podcast.',
            'evidence': 'a piece · example.com/piece', 'topic': 'a general theme',
        }]}]
        summary = write.ingest(run, state, response, stage)
        stage.balance()
        check("WRI-1: passed", summary['passed'], 1)
        check("WRI-1: tool's own angle stays authoritative",
              people['wri1@x.com']['angle'], assigned_angle)
        check("WRI-1: angle disagreement counted", summary['angle_disagreement'], 1)
        check("WRI-1: status becomes written", people['wri1@x.com']['status'], 'written')

        # WRI-2: empty/whitespace hook -> write:refused.
        state2 = _state({
            'wri2@x.com': _entry(status='tiered', tier='podcast', artifact={'kind': 'news'}),
        })
        write.prepare(run, state2, batch_size=10)
        stage2 = new_ledger().stage('write')
        r2 = [{'people': [{'key': 'wri2@x.com',
                            'angle': state2['people']['wri2@x.com']['angle'],
                            'hook': '   ', 'evidence': '', 'topic': ''}]}]
        write.ingest(run, state2, r2, stage2)
        reasons2 = {s['reason'] for s in stage2.to_dict()['stopped']}
        check("WRI-2: blank hook stops write:refused",
              'write:refused' in reasons2, True)

        # WRI-3: the write:no_angle stop path. Since 2026-10-12 only a person
        # no angle fits at all (an artifact kind the catalog does not know)
        # gets '': prepare() records them and ingest() stops them
        # write:no_angle, with no model response needed for that key. A
        # no-artifact mentorship person beside them now gets an angle.
        state3 = _state({
            'wri3a@x.com': _entry(status='tiered', tier='mentorship', artifact={'kind': 'none'}),
            'wri3b@x.com': _entry(status='tiered', tier='mentorship', artifact={'kind': 'webinar'}),
        })
        write.prepare(run, state3, batch_size=10)
        no_angle_keys = state3.get(write.NO_ANGLE_FIELD, [])
        check("WRI-3: only the unknown-kind person got no angle", no_angle_keys, ['wri3b@x.com'])
        got_angle_key = 'wri3a@x.com'
        stage3 = new_ledger().stage('write')
        r3 = [{'people': [{'key': got_angle_key,
                            'angle': state3['people'][got_angle_key]['angle'],
                            'hook': 'i was looking for operators in boston and found you on '
                                    'linkedin. would love your take on advising.',
                            'evidence': 'e · example.com', 'topic': 't'}]}]
        write.ingest(run, state3, r3, stage3)
        stage3.balance()
        reasons3 = {s['id']: s['reason'] for s in stage3.to_dict()['stopped']}
        check("WRI-3: the no-angle person stops write:no_angle",
              reasons3, {'wri3b@x.com': 'write:no_angle'})

        # WRI-7 (10-09: 7 people, 6 with paid emails, stopped write:no_angle):
        # three no-artifact podcast people in one chunk all get an angle,
        # distinct, a linkedin one (the "found you on linkedin" form), never
        # chatgpt. Two no-artifact mentorship people both get one too.
        state7 = _state({f'wri7{c}@x.com': _entry(status='tiered', tier='podcast',
                                                    artifact={'kind': 'none'})
                         for c in 'abc'})
        state7['people'].update({f'wri7m{c}@x.com': _entry(status='tiered', tier='mentorship',
                                                           artifact={'kind': 'none'})
                                 for c in 'ab'})
        paths7 = write.prepare(run, state7, batch_size=10)
        angles7 = {k: v['angle'] for k, v in state7['people'].items()}
        podcast7 = [angles7[f'wri7{c}@x.com'] for c in 'abc']
        check("WRI-7: nobody stopped for want of an angle", state7.get(write.NO_ANGLE_FIELD), [])
        check("WRI-7: every no-artifact person has an angle", all(angles7.values()), True)
        # Only the true provenance is honest for a no-artifact person (we found
        # them searching linkedin): 'searching linkedin for a topic', plus
        # 'looking for guests' for podcast. Never a feed post or a google hit
        # they don't have; never the podcast-guest search for mentorship.
        check("WRI-7: podcast angles are only the honest no-artifact ones",
              set(podcast7) <= {'searching linkedin for a topic', 'looking for guests'}, True)
        check("WRI-7: mentorship never gets the podcast-guest angle",
              {angles7[f'wri7m{c}@x.com'] for c in 'ab'}, {'searching linkedin for a topic'})
        check("WRI-7: no chatgpt angle on a no-artifact person",
              'chatgpt' in angles7.values(), False)
        check("WRI-7: every angle fits a linkedin find",
              all('linkedin' in ANGLE_FITS.get(a, ()) for a in angles7.values()), True)
        check("WRI-7: all five in the one write batch",
              state7['batches']['write'], [sorted(state7['people'])])
        check("WRI-7: one prompt", len(paths7), 1)

        # WRI-8: twelve no-artifact podcast people in one chunk of 12 run out
        # of the two honest no-artifact angles; they reuse, nobody stops.
        state8 = _state({f'wri8-{i:02d}': _entry(status='tiered', tier='podcast',
                                                  artifact={'kind': 'none'})
                         for i in range(12)})
        write.prepare(run, state8, batch_size=12)
        check("WRI-8: nobody stopped when angles run out", state8.get(write.NO_ANGLE_FIELD), [])
        check("WRI-8: reuse is spread over the two honest angles (6 each)",
              sorted(Counter(v['angle'] for v in state8['people'].values()).values()), [6, 6])

        # WRI-4: unparseable response stops the whole batch.
        state4 = _state({'wri4@x.com': _entry(status='tiered', tier='podcast',
                                               artifact={'kind': 'news'})})
        write.prepare(run, state4, batch_size=10)
        stage4 = new_ledger().stage('write')
        write.ingest(run, state4, [None], stage4)
        reasons4 = {s['reason'] for s in stage4.to_dict()['stopped']}
        check("WRI-4: unparseable response stops write:unparseable_response",
              'write:unparseable_response' in reasons4, True)

        # WRI-5: a key in the batch missing from the response stops
        # write:not_in_response.
        state5 = _state({'wri5@x.com': _entry(status='tiered', tier='podcast',
                                               artifact={'kind': 'news'})})
        write.prepare(run, state5, batch_size=10)
        stage5 = new_ledger().stage('write')
        write.ingest(run, state5, [{'people': []}], stage5)
        reasons5 = {s['reason'] for s in stage5.to_dict()['stopped']}
        check("WRI-5: missing key stops write:not_in_response",
              'write:not_in_response' in reasons5, True)

        # WRI-6: a response with FEWER people than the batch sent stops the
        # WHOLE batch, not just the missing key(s) — same short-response
        # guard as identify (IDE-8).
        state6 = _state({
            'wri6a@x.com': _entry(status='tiered', tier='podcast', artifact={'kind': 'news'}),
            'wri6b@x.com': _entry(status='tiered', tier='podcast', artifact={'kind': 'news'}),
        })
        write.prepare(run, state6, batch_size=10)
        angle6a = state6['people']['wri6a@x.com']['angle']
        stage6 = new_ledger().stage('write')
        r6 = [{'people': [{'key': 'wri6a@x.com', 'angle': angle6a,
                            'hook': 'was reading a piece. would love you on my podcast.',
                            'evidence': 'e · example.com', 'topic': 't'}]}]  # only 1 of 2
        s6 = write.ingest(run, state6, r6, stage6)
        reasons6 = {s['id']: s['reason'] for s in stage6.to_dict()['stopped']}
        check("WRI-6: both keys stop, not just the missing one", s6['stopped'], 2)
        check("WRI-6: the present-but-short-batch key stops too",
              reasons6.get('wri6a@x.com'), 'write:not_in_response')
        check("WRI-6: the actually-missing key stops too",
              reasons6.get('wri6b@x.com'), 'write:not_in_response')


# ===================================================================== JUDGE

_BATCH4_HOOKS = (
    ('Brigs LLC', 'brigsllc.com',
     "i was on chatgpt asking why condo fees keep rising and you came up in a boston globe "
     "piece about owners who think they bought an apartment when they actually bought into "
     "a business. would love to have you unpack that on my podcast."),
    ('J Street Companies', 'jstreetcompanies.com',
     "i was reading up on property managers in dallas and a bisnow piece had you talking "
     "about building for the missing middle, big enough for real infrastructure but still "
     "personal. would love to have you dig into that on my podcast."),
    ('JD Property Management', 'jdpropmgmt.com',
     "i was looking for property management leaders with good stories for the podcast and "
     "your linkedin post about going from resident manager to running the show got me. "
     "would love to have you unpack that climb on my podcast."),
    ('Maple Leaf Management', 'mapleleafmgt.com',
     "went down a rabbit hole on the early 80s reo wave and found your bio, you ran the "
     "fannie mae freddie mac desk selling off repossessions. would love to have you on my "
     "podcast to talk about turning a downturn into a business."),
    ('The Hawkeye Group', 'thehawkeyegroup.com',
     "was listening to the investing in iowa show, you found real estate through a mentor "
     "after starting in wholesale and now you're four generations in. would love to have "
     "you on my podcast to talk about building something that outlasts you."),
    ('Incity Properties Holdings', 'incityinc.com',
     "your post about the smith tower deal came up in my feed. landing that one as a "
     "seattle native is pretty cool. would love to have you talk about bringing an old "
     "seattle landmark back to life, on my podcast."),
    ('Dvora Life', 'dvoralife.com',
     "an industry magazine piece on jersey city's old industrial buildings had you "
     "wondering where an architect named oakman would live if he were building today. "
     "would love to have you talk about designing around a neighborhood's history on my "
     "podcast."),
    ('Anterra', 'anterra.com',
     "i was looking through linkedin for texas multifamily people talking about ai and "
     "found your post about the noi panel you spoke on at imn's dallas forum. i would love "
     "for you to bring that conversation onto my podcast."),
    ('Hubbell Realty', 'hubbellrealty.com',
     "was digging into the des moines market and a business record piece mentioned you "
     "spent two years in your parents' basement on straight commission starting out. would "
     "love to have you talk about betting on yourself blind on my podcast."),
    ('Elliron Residential', 'ellironres.com',
     "i was googling how pm firms keep clients from feeling like a number while they scale "
     "and found your linkedin post about staying focused instead of chasing bigger. would "
     "you talk about that approach on my podcast?"),
)


def test_judge_regex() -> None:
    # JUD-1: the load-bearing case. All ten batch-4 approved hooks, verbatim,
    # against their real companies and domains, must return ZERO findings —
    # and their ten openers must be pairwise distinct. If any of the ten
    # fails, the rule is wrong, not the hook.
    openers = []
    for company, domain, hook in _BATCH4_HOOKS:
        findings = regex_judge(hook, company=company, domain=domain)
        check(f"JUD-1: '{company}' hook has zero findings", findings, [])
        openers.append(opener_key(hook))
    check("JUD-1: all ten openers are distinct", len(set(openers)), len(openers))

    # JUD-2: an em or en dash anywhere fires judge:em_dash.
    hook_em = f"was reading a piece {EM_DASH} would love you on my podcast."
    codes2 = [f.code for f in regex_judge(hook_em, company='Acme Co', domain='acme.com')]
    check("JUD-2: em dash detected", 'judge:em_dash' in codes2, True)

    # JUD-3: judge:company_named fires on a company-name token AND on a
    # domain-derived token that isn't in the company's display name at all.
    codes3a = [f.code for f in regex_judge(
        "was reading about sterling and would love you on my podcast.",
        company='The Sterling Group', domain='sun-valley-mgmt.com')]
    check("JUD-3: company display name token caught", 'judge:company_named' in codes3a, True)
    codes3b = [f.code for f in regex_judge(
        "was reading about that valley project and would love you on my podcast.",
        company='The Sterling Group', domain='sun-valley-mgmt.com')]
    check("JUD-3: domain-only token ('valley') also caught",
          'judge:company_named' in codes3b, True)
    check("JUD-3: legal suffixes and generic tokens never trigger it",
          company_tokens('The Sterling Group', 'sun-valley-mgmt.com') & {'the', 'group'}, set())

    # JUD-4: a capitalised opener fires (the field is stored lowercase-first).
    codes4 = [f.code for f in regex_judge(
        "Was reading a piece and would love you on my podcast.",
        company='Acme', domain='acme.com')]
    check("JUD-4: capitalised opener detected", 'judge:capitalised_opener' in codes4, True)

    # JUD-5: over MAX_CHARS fires judge:too_long.
    long_hook = ('was reading up on a topic that goes on and on and on. ' * 8) + 'my podcast.'
    check_true("JUD-5: fixture is actually over the limit", len(long_hook) > judge.MAX_CHARS)
    codes5 = [f.code for f in regex_judge(long_hook, company='Acme', domain='acme.com')]
    check("JUD-5: too_long detected", 'judge:too_long' in codes5, True)

    # JUD-6: a banned-tell phrase fires judge:banned_tell.
    codes6 = [f.code for f in regex_judge(
        "quick question, would love you on my podcast.", company='Acme', domain='acme.com')]
    check("JUD-6: banned tell detected", 'judge:banned_tell' in codes6, True)

    # JUD-7: the NARROW discovery-verb rule fires on "(i) <verb> your/his/
    # her/their ..." at the very start.
    codes7 = [f.code for f in regex_judge(
        "i saw your interview and would love you on my podcast.",
        company='Acme', domain='acme.com')]
    check("JUD-7: discovery verb at the opener detected",
          'judge:discovery_verb' in codes7, True)

    # JUD-8: approved provenance phrasing from real batch-4 hooks must NOT
    # fire the discovery-verb rule — 'was' is not a discovery verb.
    codes8a = [f.code for f in regex_judge(
        "i was reading up on property managers in dallas and would love you on my podcast.",
        company='Acme', domain='acme.com')]
    codes8b = [f.code for f in regex_judge(
        "was digging into the des moines market. would love you on my podcast.",
        company='Acme', domain='acme.com')]
    check("JUD-8: 'i was reading up on...' does not fire discovery_verb",
          'judge:discovery_verb' in codes8a, False)
    check("JUD-8: 'was digging into...' does not fire discovery_verb",
          'judge:discovery_verb' in codes8b, False)

    # JUD-9: no mention of 'podcast' fires judge:no_invite.
    codes9 = [f.code for f in regex_judge(
        "was reading a great piece about your work.", company='Acme', domain='acme.com')]
    check("JUD-9: missing invite detected", 'judge:no_invite' in codes9, True)

    # JUD-10: a repeated four-word opener (already in batch_openers) fires
    # judge:duplicate_opener; a fresh one does not.
    prior = [opener_key("was reading a piece about your recent work")]
    codes10_dup = [f.code for f in regex_judge(
        "was reading a piece about something else. my podcast awaits.",
        company='Acme', domain='acme.com', batch_openers=prior)]
    codes10_fresh = [f.code for f in regex_judge(
        "went down a rabbit hole on your work. my podcast awaits.",
        company='Acme', domain='acme.com', batch_openers=prior)]
    check("JUD-10: repeated opener detected", 'judge:duplicate_opener' in codes10_dup, True)
    check("JUD-10: distinct opener not flagged",
          'judge:duplicate_opener' in codes10_fresh, False)

    # JUD-16: mentorship tier, an advising ask (closed-list phrase, real
    # cohort-b1 shape) -> zero findings. Also covers the other closed-list
    # phrases and the "would love to" / "?" ask-form fallback the DEFECT
    # explicitly calls out (2026-09-15-cohort-b1).
    mentorship_clean_hooks = (
        "was searching linkedin for property management owners around the valley when "
        "your profile came up, thirty plus years running the same shop. would you be "
        "open to advising on what i'm building?",
        "i was googling affordable housing developers and found your profile. would love "
        "to pick your brain sometime on how those deals come together.",
        "was reading up on real estate execs and found the note about your award. would "
        "love to grab time to hear about the career that got you there.",
        "was scrolling property management linkedin and your post popped up. would you be "
        "up for a quick call sometime to talk through how you think about staffing?",
    )
    for hook in mentorship_clean_hooks:
        findings16 = regex_judge(hook, company='Acme Co', domain='acme.com', tier='mentorship')
        check(f"JUD-16: mentorship advising ask passes clean ({hook[:30]!r})", findings16, [])

    # JUD-17: a mentorship hook that mentions the podcast is the WRONG lane
    # -> judge:wrong_lane_invite, not judge:no_invite (it did ask, just for
    # the wrong thing).
    wrong_lane_hook = (
        "went down a rabbit hole on family run property companies and landed on the "
        "writeup about you taking over as ceo. would love to hear that handoff story on "
        "my podcast."
    )
    codes17 = [f.code for f in regex_judge(
        wrong_lane_hook, company='Acme Co', domain='acme.com', tier='mentorship')]
    check("JUD-17: wrong-lane podcast mention flagged", 'judge:wrong_lane_invite' in codes17, True)
    check("JUD-17: not double-flagged as no_invite", 'judge:no_invite' in codes17, False)

    # JUD-18: a mentorship hook that only describes and never asks -> still
    # judge:no_invite (some invite is still required, just not a podcast one).
    no_ask_hook = (
        "was reading up on real estate execs and found the note about your award. that "
        "career is a hell of a run."
    )
    codes18 = [f.code for f in regex_judge(
        no_ask_hook, company='Acme Co', domain='acme.com', tier='mentorship')]
    check("JUD-18: no ask at all still no_invite", 'judge:no_invite' in codes18, True)

    # JUD-19: podcast-tier behaviour is unchanged by the lane-aware rule — an
    # advisor-style closed-list phrase with no "podcast" mention still fires
    # judge:no_invite when the tier is podcast (or unset, today's default).
    advisor_phrase_no_podcast = "would love to pick your brain on how you built that."
    codes19a = [f.code for f in regex_judge(
        advisor_phrase_no_podcast, company='Acme', domain='acme.com', tier='podcast')]
    codes19b = [f.code for f in regex_judge(
        advisor_phrase_no_podcast, company='Acme', domain='acme.com')]  # tier omitted
    check("JUD-19: podcast tier still requires 'podcast'", 'judge:no_invite' in codes19a, True)
    check("JUD-19: default (unset) tier still requires 'podcast'",
          'judge:no_invite' in codes19b, True)


def test_judge_ingest() -> None:
    with tempfile.TemporaryDirectory() as td:
        run = _FakeRunDir(td)

        # JUD-11: verdict 'pass' on an already-clean hook -> passes as-is,
        # status 'judged', no rewritten/model_reject flags.
        clean_hook = "was reading a trade piece about your work. would love you on my podcast."
        state11 = _state({
            'jud11@x.com': _entry(status='written', tier='podcast', hook=clean_hook,
                                   company='Acme Co', domain='acme.com'),
        })
        paths11 = judge.prepare(run, state11, batch_size=10)
        text11 = _prompt_text(paths11[0])
        check("JUD-11 prepare: prompt carries an explicit count assertion",
              'This batch has 1 people' in text11 and 'exactly 1 entries' in text11, True)
        stage11 = new_ledger().stage('judge')
        r11 = [{'people': [{'key': 'jud11@x.com', 'verdict': 'pass',
                             'reasons': [], 'hook': ''}]}]
        s11 = judge.ingest(run, state11, r11, stage11)
        stage11.balance()
        check("JUD-11: passes", s11['passed'], 1)
        check("JUD-11: hook unchanged", state11['people']['jud11@x.com']['hook'], clean_hook)
        check("JUD-11: status becomes judged", state11['people']['jud11@x.com']['status'], 'judged')
        flags11 = {f['reason'] for f in stage11.to_dict()['flags']}
        check("JUD-11: no rewritten flag on a clean pass", 'judge:rewritten' in flags11, False)

        # JUD-12: verdict 'rewrite' with a corrected hook that is now clean
        # -> passes with the NEW hook, flagged judge:rewritten and
        # judge:model_reject.
        bad_hook = "Quick question, was reading about your work. my podcast awaits."
        good_hook = "was reading about your work. would love you on my podcast."
        state12 = _state({
            'jud12@x.com': _entry(status='written', tier='podcast', hook=bad_hook,
                                   company='Acme Co', domain='acme.com'),
        })
        judge.prepare(run, state12, batch_size=10)
        stage12 = new_ledger().stage('judge')
        r12 = [{'people': [{'key': 'jud12@x.com', 'verdict': 'rewrite',
                             'reasons': ['banned tell, capitalised opener'], 'hook': good_hook}]}]
        s12 = judge.ingest(run, state12, r12, stage12)
        stage12.balance()
        check("JUD-12: passes with the rewritten hook", s12['passed'], 1)
        check("JUD-12: stored hook is the rewrite",
              state12['people']['jud12@x.com']['hook'], good_hook)
        flags12 = {f['reason'] for f in stage12.to_dict()['flags']}
        check("JUD-12: flagged judge:rewritten", 'judge:rewritten' in flags12, True)
        check("JUD-12: flagged judge:model_reject", 'judge:model_reject' in flags12, True)

        # JUD-13: verdict 'rewrite' but the rewritten hook STILL has a
        # finding -> stops judge:rewrite_failed (codes in detail), drops the
        # tier to mentorship, clears the angle, flags
        # judge:dropped_to_mentorship, AND records the surviving finding as
        # its own flag regardless of the stop.
        still_bad_hook = f"was reading about your work {EM_DASH} would love you on my podcast."
        state13 = _state({
            'jud13@x.com': _entry(status='written', tier='podcast', angle='chatgpt',
                                   hook='Quick question about your work.',
                                   company='Acme Co', domain='acme.com'),
        })
        judge.prepare(run, state13, batch_size=10)
        stage13 = new_ledger().stage('judge')
        r13 = [{'people': [{'key': 'jud13@x.com', 'verdict': 'rewrite',
                             'reasons': ['banned tell'], 'hook': still_bad_hook}]}]
        s13 = judge.ingest(run, state13, r13, stage13)
        d = stage13.to_dict()
        reasons13 = {s['reason']: s['detail'] for s in d['stopped']}
        flags13 = {f['reason'] for f in d['flags']}
        check("JUD-13: stops rewrite_failed", 'judge:rewrite_failed' in reasons13, True)
        check("JUD-13: detail lists the surviving finding code",
              'judge:em_dash' in reasons13.get('judge:rewrite_failed', ''), True)
        check("JUD-13: em_dash also recorded as its own flag",
              'judge:em_dash' in flags13, True)
        check("JUD-13: dropped to mentorship tier",
              state13['people']['jud13@x.com']['tier'], 'mentorship')
        check("JUD-13: status returned to tiered (picked up a tier down)",
              state13['people']['jud13@x.com']['status'], 'tiered')
        check("JUD-13: angle cleared for reassignment",
              state13['people']['jud13@x.com']['angle'], '')
        check("JUD-13: flagged judge:dropped_to_mentorship",
              'judge:dropped_to_mentorship' in flags13, True)
        check("JUD-13: summary counts the stop", s13['stopped'], 1)

        # JUD-14: response reconciliation — a whole unparseable batch stops
        # every key with judge:unparseable_response; a key missing from an
        # otherwise-valid response stops with judge:not_in_response.
        state14 = _state({
            'jud14a@x.com': _entry(status='written', hook='h', company='Acme', domain='acme.com'),
            'jud14b@x.com': _entry(status='written', hook='h', company='Acme', domain='acme.com'),
        })
        state14['batches'] = {'judge': [['jud14a@x.com'], ['jud14b@x.com']]}
        stage14 = new_ledger().stage('judge')
        judge.ingest(run, state14, ['nonsense', {'people': []}], stage14)
        reasons14 = {s['id']: s['reason'] for s in stage14.to_dict()['stopped']}
        check("JUD-14: whole-batch unparseable response",
              reasons14.get('jud14a@x.com'), 'judge:unparseable_response')
        check("JUD-14: key missing from an otherwise valid response",
              reasons14.get('jud14b@x.com'), 'judge:not_in_response')

        # JUD-15: a response with FEWER people than its own batch stops the
        # WHOLE batch, not just the missing key(s) — same short-response
        # guard as identify (IDE-8) and write (WRI-6).
        state15 = _state({
            'jud15a@x.com': _entry(status='written', hook='h1', company='Acme', domain='acme.com'),
            'jud15b@x.com': _entry(status='written', hook='h2', company='Acme', domain='acme.com'),
        })
        state15['batches'] = {'judge': [['jud15a@x.com', 'jud15b@x.com']]}
        stage15 = new_ledger().stage('judge')
        r15 = [{'people': [{'key': 'jud15a@x.com', 'verdict': 'pass',
                             'reasons': [], 'hook': ''}]}]  # only 1 of 2
        s15 = judge.ingest(run, state15, r15, stage15)
        reasons15 = {s['id']: s['reason'] for s in stage15.to_dict()['stopped']}
        check("JUD-15: both keys stop, not just the missing one", s15['stopped'], 2)
        check("JUD-15: the present-but-short-batch key stops too",
              reasons15.get('jud15a@x.com'), 'judge:not_in_response')
        check("JUD-15: the actually-missing key stops too",
              reasons15.get('jud15b@x.com'), 'judge:not_in_response')

        # JUD-20: full ingest() pipeline, tier='mentorship' on the entry ->
        # an advising-ask hook with no podcast mention passes clean (the
        # exact 2026-09-15-cohort-b1 false-positive shape, fixed).
        mentorship_hook = (
            "would you be open to advising on what i'm building? pick your brain on how "
            "you run things."
        )
        state20 = _state({
            'jud20@x.com': _entry(status='written', tier='mentorship', hook=mentorship_hook,
                                   company='Acme Co', domain='acme.com'),
        })
        judge.prepare(run, state20, batch_size=10)
        stage20 = new_ledger().stage('judge')
        r20 = [{'people': [{'key': 'jud20@x.com', 'verdict': 'pass', 'reasons': [], 'hook': ''}]}]
        s20 = judge.ingest(run, state20, r20, stage20)
        check("JUD-20: mentorship advising hook passes via full ingest", s20['passed'], 1)
        check("JUD-20: status becomes judged",
              state20['people']['jud20@x.com']['status'], 'judged')

        # JUD-21: tier field not yet set ('') but the upstream lane
        # (person.lane, Attio's outreach_track shape) says 'Mentorship' ->
        # regex_judge falls back to it and still accepts the advisor ask.
        state21 = _state({
            'jud21@x.com': _entry(status='written', tier='', hook=mentorship_hook,
                                   company='Acme Co', domain='acme.com'),
        })
        state21['people']['jud21@x.com']['person']['lane'] = 'Mentorship'
        judge.prepare(run, state21, batch_size=10)
        stage21 = new_ledger().stage('judge')
        r21 = [{'people': [{'key': 'jud21@x.com', 'verdict': 'pass', 'reasons': [], 'hook': ''}]}]
        s21 = judge.ingest(run, state21, r21, stage21)
        check("JUD-21: lane fallback treats it as mentorship", s21['passed'], 1)

        # JUD-22 (bug sweep 2026-10-09, bug 2): verdict 'hold' stops the
        # person judge:hold with the judge's reasons as detail, before any
        # regex, so the stamp step never sees them. A pass beside it is
        # untouched.
        held_hook = f"was reading about your work {EM_DASH} would love you on my podcast."
        state22 = _state({
            'jud22a@x.com': _entry(status='written', tier='podcast', hook=held_hook,
                                    company='Acme Co', domain='acme.com'),
            'jud22b@x.com': _entry(status='written', tier='podcast', hook=clean_hook,
                                    company='Acme Co', domain='acme.com'),
        })
        state22['people']['jud22a@x.com']['person']['record_id'] = 'rec-a'
        state22['people']['jud22b@x.com']['person']['record_id'] = 'rec-b'
        paths22 = judge.prepare(run, state22, batch_size=10)
        text22 = _prompt_text(paths22[0])
        check("JUD-22 prepare: schema offers hold", '"verdict":"pass|rewrite|hold"' in text22, True)
        check("JUD-22 prepare: prompt says when to hold",
              "Return 'hold' (reasons say why) when the person must get no email" in text22
              and 'left or is deceased' in text22 and 'outside the ICP' in text22, True)
        stage22 = new_ledger().stage('judge')
        r22 = [{'people': [
            {'key': 'jud22a@x.com', 'verdict': 'hold',
             'reasons': ['retired; the firm is now owned by Associa'], 'hook': ''},
            {'key': 'jud22b@x.com', 'verdict': 'pass', 'reasons': [], 'hook': ''}]}]
        s22 = judge.ingest(run, state22, r22, stage22)
        stage22.balance()
        d22 = stage22.to_dict()
        check("JUD-22: held stops judge:hold with the reason",
              [(x['id'], x['reason'], x['detail']) for x in d22['stopped']],
              [('jud22a@x.com', 'judge:hold', 'retired; the firm is now owned by Associa')])
        check("JUD-22: held row gets no regex flags",
              [f for f in d22['flags'] if f['id'] == 'jud22a@x.com'], [])
        check("JUD-22: held status stopped at judge",
              (state22['people']['jud22a@x.com']['status'],
               state22['people']['jud22a@x.com']['stop']['reason']), ('stopped', 'judge:hold'))
        check("JUD-22: the pass beside it still passes", s22['passed'], 1)
        check("JUD-22: summary counts the hold", (s22['stopped'], s22['held']), (1, 1))

        from . import stamp as stamp_mod

        class _FakeAttio:
            def __init__(self):
                self.calls = []

            def merge(self, obj, rid, values):
                self.calls.append(rid)
                return {'data': {}}

        fake = _FakeAttio()
        st22 = new_ledger().stage('stamp')
        stamp_mod.stamp(run, state22, fake, st22, apply=True)
        check("JUD-22: stamp writes only the passed person", fake.calls, ['rec-b'])

        # No reasons given: still held, detail says so.
        state22b = _state({'jud22c@x.com': _entry(status='written', hook=clean_hook,
                                                   company='Acme', domain='acme.com')})
        judge.prepare(run, state22b, batch_size=10)
        stage22b = new_ledger().stage('judge')
        judge.ingest(run, state22b, [{'people': [{'key': 'jud22c@x.com', 'verdict': 'hold',
                                                   'reasons': [], 'hook': ''}]}], stage22b)
        check("JUD-22: hold without reasons still holds",
              [(x['reason'], x['detail']) for x in stage22b.to_dict()['stopped']],
              [('judge:hold', 'no reason given')])

        # A model that shouts the verdict ('HOLD') still holds: a hold that
        # fell through as a pass would send the email.
        state22c = _state({'jud22d@x.com': _entry(status='written', hook=clean_hook,
                                                   company='Acme', domain='acme.com')})
        judge.prepare(run, state22c, batch_size=10)
        stage22c = new_ledger().stage('judge')
        judge.ingest(run, state22c, [{'people': [{'key': 'jud22d@x.com', 'verdict': ' HOLD ',
                                                   'reasons': ['deceased'], 'hook': ''}]}], stage22c)
        check("JUD-22: an upper-case HOLD still holds",
              (state22c['people']['jud22d@x.com']['status'],
               [x['reason'] for x in stage22c.to_dict()['stopped']]), ('stopped', ['judge:hold']))


# ================================================================ SALES TIER

def test_sales_tier() -> None:
    """2026-10-09: LinkedIn sales picks get a sales hook: provenance + the
    thing, NO invite and NO ask, never AI, tours, the offer or the podcast
    (the LinkedIn message after the hook carries the proof and the ask)."""
    good = ("i was looking for property management operators in denver and found "
            "you on linkedin, the post about taking over the leasing side of the "
            "family business right as the market turned.")

    with tempfile.TemporaryDirectory() as td:
        run = _FakeRunDir(td)

        # WRS-1: the write prompt carries the sales rules, and two no-artifact
        # sales picks in one batch both get an angle (a LinkedIn pick was
        # found on linkedin), never chatgpt or a podcast-guest search.
        state = _state({
            'ws-a': _entry(status='tiered', tier='sales', artifact={'kind': 'none'}),
            'ws-b': _entry(status='tiered', tier='sales', artifact={'kind': 'none'}),
            'ws-c': _entry(status='tiered', tier='podcast', artifact={'kind': 'news'}),
        })
        paths = write.prepare(run, state, batch_size=10)
        text = _prompt_text(paths[0])
        check("WRS-1: the sales rules are in the write prompt", write.SALES_RULES in text, True)
        check("WRS-1: the prompt says no invite and no ask",
              'NO invite and NO ask' in text and 'never a question' in text, True)
        check("WRS-1: the prompt says never AI, tours or the offer",
              'never a mention of AI, tours, the offer or the podcast' in text, True)
        check("WRS-1: the prompt carries the no-artifact linkedin form",
              'found you on linkedin' in text, True)
        check("WRS-1: the prompt carries the sender voice",
              "'-mahan-'" in text and "never tells Luka's own story" in text, True)
        check("WRS-1: nobody stopped for want of an angle", state.get(write.NO_ANGLE_FIELD), [])
        sales_angles = {state['people'][k]['angle'] for k in ('ws-a', 'ws-b')}
        check("WRS-1: both no-artifact sales picks get the honest linkedin-search angle",
              sales_angles, {'searching linkedin for a topic'})
        check("WRS-1: no chatgpt or guest-search angle on a sales pick",
              sales_angles & {'chatgpt', 'looking for guests'}, set())

        podcast_only = _state({'wp': _entry(status='tiered', tier='podcast',
                                             artifact={'kind': 'news'})})
        p2 = write.prepare(run, podcast_only, batch_size=10)
        check("WRS-2: a batch with no sales pick carries no sales rules",
              write.SALES_RULES in _prompt_text(p2[0]), False)

        # JUS-1: the regex judge accepts a clean sales hook and catches an
        # ask, a pitch and a podcast mention.
        check("JUS-1: a clean sales hook has no findings",
              regex_judge(good, company='Acme Co', domain='acme.com', tier='sales'), [])
        asks = regex_judge(good + " would love to show you.", company='Acme Co',
                           domain='acme.com', tier='sales')
        check("JUS-1: an invite is judge:sales_ask", [f.code for f in asks], ['judge:sales_ask'])
        q = regex_judge("i was looking for operators in denver and found you on linkedin, open to it?",
                        company='Acme Co', domain='acme.com', tier='sales')
        check("JUS-1: a question is judge:sales_ask", [f.code for f in q], ['judge:sales_ask'])
        pitch = regex_judge("i was looking for operators in denver who use ai to book tours "
                            "and found you on linkedin.", company='Acme Co',
                            domain='acme.com', tier='sales')
        check("JUS-1: AI and tours are judge:sales_pitch",
              [(f.code, f.detail) for f in pitch], [('judge:sales_pitch', 'ai, tours')])
        pod = regex_judge("i was looking for podcast guests in denver and found you on linkedin.",
                          company='Acme Co', domain='acme.com', tier='sales')
        check("JUS-1: a podcast mention is the wrong lane",
              [f.code for f in pod], ['judge:wrong_lane_invite'])

        # JUS-4 (bug hunt 2026-10-19 P1): a sales hook starts its own
        # paragraph, so a capital first letter is never a finding there;
        # podcast keeps the lowercase-first rule.
        cap = "I" + good[1:]
        check("JUS-4: a capitalised sales hook has no findings",
              regex_judge(cap, company='Acme Co', domain='acme.com', tier='sales'), [])
        check("JUS-4: a capitalised podcast hook still fires",
              [f.code for f in regex_judge("I was reading a piece and would love you on my podcast.",
                                           company='Acme', domain='acme.com', tier='podcast')],
              ['judge:capitalised_opener'])
        check("JUS-4: the sales rules say the sales hook starts with a capital",
              'its first word starts with a capital' in write.SALES_RULES, True)
        check("P2: the sensitive-source rule names family, ethnicity and pageants",
              all(w in write.SENSITIVE_RULE for w in ('religion', 'family-business', 'age',
                                                       'ethnicity', 'pageants')), True)
        check("P2: the write task and judge task both carry it",
              (write.SENSITIVE_RULE in write._TASK, write.SENSITIVE_RULE in judge._TASK),
              (True, True))

        # JUS-2: full prepare + ingest: the judge prompt carries the same
        # sales rules, and a pass verdict on a clean sales hook passes. The
        # tier is blank here, so the upstream lane 'Sales' decides it.
        st = _state({'js': _entry(status='written', tier='', hook=good,
                                  company='Acme Co', domain='acme.com')})
        st['people']['js']['person']['lane'] = 'Sales'
        jp = judge.prepare(run, st, batch_size=10)
        check("JUS-2: the judge prompt carries the sales rules",
              write.SALES_RULES in _prompt_text(jp[0]), True)
        stage = new_ledger().stage('judge')
        s = judge.ingest(run, st, [{'people': [{'key': 'js', 'verdict': 'pass',
                                                 'reasons': [], 'hook': ''}]}], stage)
        stage.balance()
        check("JUS-2: the judge accepts a sales hook", s['passed'], 1)
        check("JUS-2: status judged", st['people']['js']['status'], 'judged')

        # JUS-3: a sales hook that still fails after the rewrite is requeued
        # at sales, never dropped to mentorship.
        st3 = _state({'js3': _entry(status='written', tier='sales', hook=good,
                                    company='Acme Co', domain='acme.com')})
        judge.prepare(run, st3, batch_size=10)
        stage3 = new_ledger().stage('judge')
        judge.ingest(run, st3, [{'people': [{
            'key': 'js3', 'verdict': 'rewrite', 'reasons': ['x'],
            'hook': good + ' want a short video?'}]}], stage3)
        p3 = st3['people']['js3']
        check("JUS-3: rewrite_failed requeues the sales pick at sales",
              (p3['tier'], p3['status'], p3['angle']), ('sales', 'tiered', ''))
        check("JUS-3: no dropped_to_mentorship flag",
              [f['reason'] for f in stage3.to_dict()['flags']
               if f['reason'] == 'judge:dropped_to_mentorship'], [])


TESTS = (test_angles, test_identify, test_tier, test_write,
         test_judge_regex, test_judge_ingest, test_sales_tier)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except LedgerError as e:
            FAILURES.append(f"{fn.__name__} raised LedgerError: {e}")
        except Exception as e:  # a fixture bug should fail loudly, not hide the rest
            FAILURES.append(f"{fn.__name__} raised {type(e).__name__}: {e}")

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all judgment tests passed "
          "(ANG-1..3, IDE-1..8, TIE-1..3, WRI-1..8, JUD-1..22, WRS-1..2, JUS-1..4)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
