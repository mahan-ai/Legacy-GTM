"""
The ledger law (context/process/e2e-tests.md): arrived = passed + stopped,
every stop carries a reason from a closed per-stage list, no row vanishes,
no row passes twice, and "no reason" is not a reason.

Tool-agnostic on purpose — this module imports nothing else in `tools/ingest`
so `tools/finder` (a separate tool) can import it as-is. Vocabularies come in
from the caller (see `reasons.py` for the ingest/dispatch ones); `Ledger` and
`Stage` enforce the law over whatever vocabulary they are handed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass


class LedgerError(Exception):
    """Raised the moment a row's accounting stops making sense."""


def row_id(obj) -> str:
    """The one deterministic identity a row is tracked by across a stage.

    Resolution order: a bare string is its own id; an object carrying a
    `ledger_id` attribute is identified by that; an Attio-shaped dict
    `{"id": {"record_id": X}}` is identified by the record id; anything else
    is unidentifiable. Never falls back to `id()` — that changes between
    runs and would make re-arriving the "same" row look like a new one.
    """
    if isinstance(obj, str):
        return obj
    if hasattr(obj, 'ledger_id'):
        return str(obj.ledger_id)
    if isinstance(obj, dict):
        id_field = obj.get('id')
        if isinstance(id_field, dict) and 'record_id' in id_field:
            return str(id_field['record_id'])
    raise LedgerError(f'unidentifiable row: {type(obj).__name__}')


def _is_single_row(rows) -> bool:
    # A str or a dict is a row in its own right (an Attio-shaped record is a
    # dict), never a collection to iterate over. An object exposing
    # `ledger_id` is likewise one row. Everything else is a row only if it
    # can't be iterated at all.
    if isinstance(rows, (str, dict)):
        return True
    if hasattr(rows, 'ledger_id'):
        return True
    return not hasattr(rows, '__iter__')


@dataclass(frozen=True)
class Stop:
    id: str
    reason: str
    detail: str = ''


class Stage:
    """One boundary in a ledger: rows arrive, then pass on or stop.

    `balance()` is the law made checkable: arrived must equal passed plus
    stopped, with every id accounted for exactly once. Flags never enter
    that count — they are notes on a row that already has a fate.
    """

    def __init__(self, name: str, allowed: frozenset[str],
                 allowed_flags: frozenset[str] = frozenset(),
                 input: str | None = None):
        self.name = name
        self.allowed = allowed
        self.allowed_flags = allowed_flags
        self.input = input
        self._arrived: dict[str, None] = {}
        self._passed: dict[str, None] = {}
        self._stopped: list[Stop] = []
        self._stopped_ids: dict[str, None] = {}
        self._flags: list[Stop] = []
        self.first_at: float | None = None
        self.last_at: float | None = None

    def _touch(self) -> None:
        now = time.monotonic()
        if self.first_at is None:
            self.first_at = now
        self.last_at = now

    def arrive(self, rows) -> None:
        items = (rows,) if _is_single_row(rows) else rows
        for row in items:
            rid = row_id(row)
            if rid in self._arrived:
                raise LedgerError(f"{self.name}: row {rid} arrived twice")
            self._arrived[rid] = None
            self._touch()

    def pass_on(self, row) -> None:
        rid = row_id(row)
        if rid not in self._arrived:
            raise LedgerError(f"{self.name}: row {rid} passed but never arrived")
        if rid in self._passed or rid in self._stopped_ids:
            raise LedgerError(f"{self.name}: row {rid} appears twice")
        self._passed[rid] = None
        self._touch()

    def stop(self, row, reason, detail: str = '') -> None:
        rid = row_id(row)
        if rid not in self._arrived:
            raise LedgerError(f"{self.name}: row {rid} stopped but never arrived")
        if rid in self._passed or rid in self._stopped_ids:
            raise LedgerError(f"{self.name}: row {rid} appears twice")
        if not reason:
            raise LedgerError('no reason is not a reason')
        if reason not in self.allowed:
            raise LedgerError(
                f"{self.name}: '{reason}' is not in the closed reason list; "
                f"add it to reasons.py first"
            )
        self._stopped.append(Stop(id=rid, reason=reason, detail=detail))
        self._stopped_ids[rid] = None
        self._touch()

    def flag(self, row, reason, detail: str = '') -> None:
        # Informational only: never touches _passed/_stopped/balance. A row
        # may carry several flags, so no "already flagged" check.
        rid = row_id(row)
        if rid not in self._arrived:
            raise LedgerError(f"{self.name}: row {rid} flagged but never arrived")
        if not reason or reason not in self.allowed_flags:
            raise LedgerError(
                f"{self.name}: '{reason}' is not in the closed flag list; "
                f"add it to reasons.py first"
            )
        self._flags.append(Stop(id=rid, reason=reason, detail=detail))
        self._touch()

    def balance(self) -> None:
        arrived = len(self._arrived)
        passed = len(self._passed)
        stopped = len(self._stopped_ids)
        if arrived == passed + stopped:
            return
        unaccounted = [rid for rid in self._arrived
                       if rid not in self._passed and rid not in self._stopped_ids]
        phantom = [rid for rid in self._passed if rid not in self._arrived]
        phantom += [rid for rid in self._stopped_ids if rid not in self._arrived]
        raise LedgerError(
            f"{self.name}: arrived {arrived} != passed {passed} + stopped {stopped}"
            f"; unaccounted ({len(unaccounted)}) {unaccounted[:10]}"
            f"; phantom ({len(phantom)}) {phantom[:10]}"
        )

    def to_dict(self) -> dict:
        d: dict = {'name': self.name}
        if self.input is not None:
            d['input'] = self.input
        d['arrived'] = len(self._arrived)
        d['passed'] = len(self._passed)
        d['stopped'] = [{'id': s.id, 'reason': s.reason, 'detail': s.detail}
                         for s in self._stopped]
        d['flags'] = [{'id': s.id, 'reason': s.reason, 'detail': s.detail}
                       for s in self._flags]
        seconds = 0.0
        if self.first_at is not None and self.last_at is not None:
            seconds = round(self.last_at - self.first_at, 3)
        d['seconds'] = seconds
        return d


class Ledger:
    """One run's set of stages, in the order they were first used.

    Pass `vocabulary` (typically `reasons.REASONS`) to close both the set of
    valid stage names and each stage's set of valid stop reasons. Without a
    vocabulary a stage still exists but starts with an empty allowed set —
    fail closed, not fail open: nothing is a valid reason until it is named
    somewhere, exactly as the law asks.
    """

    def __init__(self, tool: str, vocabulary: dict[str, frozenset] | None = None,
                 flag_vocabulary: dict[str, frozenset] | None = None):
        self.tool = tool
        self._vocabulary = vocabulary
        self._flag_vocabulary = flag_vocabulary
        self._stages: dict[str, Stage] = {}

    def stage(self, name: str, input: str | None = None) -> Stage:
        if name in self._stages:
            return self._stages[name]
        if self._vocabulary is not None and name not in self._vocabulary:
            raise LedgerError(
                f"{self.tool}: unknown stage '{name}'; add it to reasons.py first"
            )
        allowed = self._vocabulary[name] if self._vocabulary is not None else frozenset()
        allowed_flags = frozenset()
        if self._flag_vocabulary is not None:
            allowed_flags = self._flag_vocabulary.get(name, frozenset())
        stg = Stage(name, allowed, allowed_flags, input=input)
        self._stages[name] = stg
        return stg

    def balance(self) -> None:
        errors = []
        for stg in self._stages.values():
            try:
                stg.balance()
            except LedgerError as e:
                errors.append(str(e))
        if errors:
            raise LedgerError('; '.join(errors))

    def balanced(self) -> bool:
        try:
            self.balance()
            return True
        except LedgerError:
            return False

    def to_dict(self) -> list[dict]:
        return [stg.to_dict() for stg in self._stages.values()]

    def render(self) -> str:
        lines: list[str] = []
        for stg in self._stages.values():
            try:
                stg.balance()
                status = 'BALANCED'
            except LedgerError:
                status = 'UNBALANCED'
            lines.append(
                f"{stg.name}  arrived {len(stg._arrived)}  "
                f"passed {len(stg._passed)}  stopped {len(stg._stopped_ids)}  {status}"
            )
        for stg in self._stages.values():
            if not stg._stopped:
                continue
            by_reason: dict[str, list[str]] = {}
            for s in stg._stopped:
                by_reason.setdefault(s.reason, []).append(s.id)
            lines.append(f"-- {stg.name} stopped, by reason --")
            for reason, ids in by_reason.items():
                shown = ', '.join(ids[:5])
                lines.append(f"  {reason}  ({len(ids)})  {shown}")
        return '\n'.join(lines)
