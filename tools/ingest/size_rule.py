"""
The one size rule: is an account size-eligible, and which batch band does
it fill (Luka, 2026-10-21, "Yes, build it now" + "Unknown size = small
side"; `context/research/account-pool-audit-2026-10-21.md`).

`employee_range` is vendor headcount, ~3x wrong for PM firms
(`context/research/account-mapping.md` Rule 10: never size-gate on one
headcount source), and the September mapping size-checked every account it
stamped `icp_status` In ICP (undersize/oversize verdicts). So:

- an In ICP account is in size at any vendor range below 251-1K: 11-50 and
  51-250 keep their band, blank and 1-10 fill the 11-50 (small) side;
- an account nobody verified (any other `icp_status`) needs a vendor range
  in `icp.json` `size_bands` (11-50 or 51-250);
- anything else (In ICP at 251-1K or above, unverified 1-10) has no band.

Every size check uses `size_band`: the planner's pick (`tools/planner/
accounts.py`, which stamps the band on each pick, so routing and the
allocator compare the band, never the raw vendor range, against a row's
'11-250'), and the ICP gate at bank and dispatch preflight
(`qualify.qualify_coded`). Stdlib only: it ships in the gtm-ingest Lambda.
"""
from __future__ import annotations

import json
import os

from .attio import Attio

IN_ICP = 'In ICP'
BAND_51_250 = '51-250'
BAND_11_50 = '11-50'
# The vendor ranges an In ICP account fills the small side from.
SMALL_SIDE_IN_ICP = ('', '1-10')

_ICP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icp.json')
_BANDS: tuple[str, ...] | None = None


def unverified_bands() -> tuple[str, ...]:
    """`icp.json` `size_bands`, read once: the ranges an unverified account
    needs."""
    global _BANDS
    if _BANDS is None:
        with open(_ICP_PATH) as f:
            _BANDS = tuple(json.load(f)['size_bands'])
    return _BANDS


def size_band(company: dict | None, bands=None) -> str | None:
    """The band this account fills (`BAND_51_250` / `BAND_11_50`, or the
    vendor range itself when it is one of `bands`), or None when it is not
    size-eligible. `bands` defaults to `icp.json` `size_bands`; the ICP gate
    passes its own loaded config. Out/Unreachable/Borderline are other
    gates' stops, not this function's."""
    if not company:
        return None
    bands = unverified_bands() if bands is None else tuple(bands)
    size = Attio.value(company, 'employee_range') or ''
    if size in bands:
        return size
    if (Attio.value(company, 'icp_status') or '') == IN_ICP and size in SMALL_SIDE_IN_ICP:
        return BAND_11_50
    return None
