"""
The per-run soft spend cap (`decisions.md`: "Roll with it for now. Report
cost per run"). Pure — no I/O, no knowledge of Apify or any vendor — so
every station can gate on it without importing anything heavier.

Stations gate with `would_exceed` BEFORE a paid call and `charge(...,
usd=run.usd)` after an Apify run so the real `usageTotalUsd` replaces the
estimate the caller gated on. A finder vendor's pay-on-found calls charge
with no `usd` override (`credits * unit_cost` is the whole bill, known up
front); an Apify run's estimate is only ever a planning number, replaced by
`run.usd` the moment the run finishes.
"""
from __future__ import annotations


class Budget:
    def __init__(self, cap_usd: float, unit_cost: dict[str, float]) -> None:
        self.cap_usd = cap_usd
        self.unit_cost = dict(unit_cost)
        self.spent_usd = 0.0
        self.by_kind: dict[str, float] = {}

    def estimate(self, kind: str, n: int = 1) -> float:
        """`n` at `kind`'s unit cost. An unknown `kind` estimates to $0
        rather than raising — a caller charging a real, known `usd` for a
        cost this module has no rate for (a one-off) must not be blocked by
        `estimate()` alone; `would_exceed` still catches a real overspend
        because `charge()` records the true amount either way."""
        return self.unit_cost.get(kind, 0.0) * n

    def would_exceed(self, kind: str, n: int = 1) -> bool:
        return self.spent_usd + self.estimate(kind, n) > self.cap_usd

    def charge(self, kind: str, n: int = 1, usd: float | None = None) -> None:
        amount = self.estimate(kind, n) if usd is None else usd
        self.spent_usd += amount
        self.by_kind[kind] = self.by_kind.get(kind, 0.0) + amount

    def exceeded(self) -> bool:
        return self.spent_usd > self.cap_usd

    def to_dict(self) -> dict:
        return {
            'cap_usd': self.cap_usd,
            'spent_usd': round(self.spent_usd, 4),
            'by_kind': {k: round(v, 4) for k, v in self.by_kind.items()},
        }
