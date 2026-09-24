"""
WPU13's own closed reason and flag vocabulary (`context/process/
12-linkedin-engine-prd.md` 10.2 WPU13, 3.7's eight-step restore, 9.6).

**This is the tool's own closed list for WPU13** (precedent:
`tools/linkedin/probe/reasons.py`, which is WPU3b's own closed list on the
identical "this is a different machine at a different time" grounds).
`tools/linkedin/reasons.py` is NOT touched by this package and no code
here enters the engine's mirror test (`tools/linkedin/test_reasons.py`,
which only ever compares `tools/linkedin/reasons.py` against
`convex/reasons.ts`). Data only, no logic beyond the module constants
themselves.
"""
from __future__ import annotations

WPU13_STAGES = ("export", "retention", "restore_steps", "quarantine", "reconcile", "gap_orders", "regenerate")

BACKUP_REASONS = {"export": frozenset({"backup:export_failed"}), "retention": frozenset({"backup:pruned_over_retention", "backup:same_week_replaced"})}
BACKUP_FLAGS = {}

RESTORE_REASONS = {
    "restore_steps": frozenset({"restore:live_not_paused", "restore:live_attempt_in_flight", "restore:target_not_isolated", "restore:env_local_changed", "restore:import_failed", "restore:control_not_reapplied", "restore:quarantine_mismatch", "restore:provider_reads_skipped", "restore:gap_had_no_sends", "restore:second_send_detected", "restore:snapshot_slot_replayed", "restore:redraw_failed", "restore:step7_not_run_by_rule", "restore:resumed_before_review", "restore:verify_export_failed", "restore:target_not_started"}),
    "quarantine": frozenset({"quarantine:terminal_state", "quarantine:not_due_before_restore", "quarantine:no_step_possible"}),
    "reconcile": frozenset({"restore:held_needs_human"}),
    "gap_orders": frozenset({"restore:order_missing_from_snapshot"}),
    "regenerate": frozenset({"restore:seat_not_eligible_for_draw", "restore:redraw_failed"})}
RESTORE_FLAGS = {"quarantine": frozenset({"quarantine:outbox_row_quarantined", "quarantine:no_surviving_outbox_row"}), "reconcile": frozenset({"reconcile:delivered_provider_read", "reconcile:delivered_attio_activity", "reconcile:absent_due_after_pause", "reconcile:absent_daily_ledger_not_sent"})}
RUN_REFUSALS = ("backup:prod_refused", "backup:dir_inside_repo", "backup:dir_inside_git_worktree", "restore:target_is_dev", "restore:target_is_prod", "restore:target_is_env_local", "restore:snapshot_not_found")
