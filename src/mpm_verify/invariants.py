"""Halbwachs P' = P -> B Verification Wrapper over MP/M + Pascal/MT+ + PL/I Invariants I1..I6.

Invariants checked at every synchronous observation tick:
  I1_NO_MX_DEADLOCK_ON_ABORT         No terminated PD holds any MX/RPL token or record lock
  I2_NO_PRIORITY_CYCLE_OR_STARVATION Dispatch loop carries PreDelay and runnable IDLE fallback
  I3_NO_RECORD_LOCK_CONFLICT         No concurrent LOCKED overlap or multi-owner record locks
  I4_NO_OVERLAY_OR_BANK_OVERFLOW     Overlay RAM <= ceiling and memory banks disjoint below common
  I5_NO_SILENT_ARITHMETIC_CONTINUATION Fatal PL/I conditions never silently resume past fault
  I6_NO_AMBIGUOUS_RPL_EXECUTION      No privileged RPL executes under A_tau!=1, Phi_4<commit, or taint
"""

from __future__ import annotations

from mpm_core.halbwachs import VerificationWrapper, WatchingGuard, WrapperReport
from mpm_rtm.kernel import MpmRtmKernel
from pascal_mt_rt.overlays import OverlayManager
from pl1_guard.conditions import ConditionSupervisor

INVARIANT_NAMES: tuple[str, ...] = (
    "I1_NO_MX_DEADLOCK_ON_ABORT",
    "I2_NO_PRIORITY_CYCLE_OR_STARVATION",
    "I3_NO_RECORD_LOCK_CONFLICT",
    "I4_NO_OVERLAY_OR_BANK_OVERFLOW",
    "I5_NO_SILENT_ARITHMETIC_CONTINUATION",
    "I6_NO_AMBIGUOUS_RPL_EXECUTION",
)


class MpmVerificationWrapper:
    """Synchronous past-time safety wrapper P' = P -> B across all three operational pillars."""

    def __init__(self) -> None:
        self._wrapper = VerificationWrapper(
            INVARIANT_NAMES,
            guard=WatchingGuard("mpm_frontier_guard", "MONITORED", "PREEMPTED_SAFE_HOLD"),
        )
        self._tick = 0

    @property
    def tick(self) -> int:
        return self._tick

    def observe(
        self,
        *,
        kernel: MpmRtmKernel | None = None,
        overlay_mgr: OverlayManager | None = None,
        pl1_supervisor: ConditionSupervisor | None = None,
        ambiguous_rpl_executed: bool = False,
        abort_cond: bool = False,
        abort_reason: str = "",
    ) -> WrapperReport:
        self._tick += 1
        bad: dict[str, bool] = {name: False for name in INVARIANT_NAMES}

        if kernel is not None:
            bad["I1_NO_MX_DEADLOCK_ON_ABORT"] = kernel.has_leaked_ownership()
            idle_pd = kernel.get_process(kernel.idle_pid)
            bad["I2_NO_PRIORITY_CYCLE_OR_STARVATION"] = (
                idle_pd is None or kernel.running_pid not in kernel._processes
            )
            bad["I3_NO_RECORD_LOCK_CONFLICT"] = kernel.locks.has_conflicts()
            if not kernel.memory.verify_isolation():
                bad["I4_NO_OVERLAY_OR_BANK_OVERFLOW"] = True

        if overlay_mgr is not None and not overlay_mgr.verify_bounds():
            bad["I4_NO_OVERLAY_OR_BANK_OVERFLOW"] = True

        if pl1_supervisor is not None and pl1_supervisor.silent_continuation_detected:
            bad["I5_NO_SILENT_ARITHMETIC_CONTINUATION"] = True

        if ambiguous_rpl_executed:
            bad["I6_NO_AMBIGUOUS_RPL_EXECUTION"] = True

        return self._wrapper.check(
            tick=self._tick,
            bad_signals=bad,
            abort_cond=abort_cond or any(bad.values()),
            abort_reason=abort_reason,
            allow_recovery=not any(bad.values()),
        )
