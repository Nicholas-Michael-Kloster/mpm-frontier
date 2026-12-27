"""Deterministic Cross-Pillar Adversarial Benchmark Suite (Scenarios A..E).

Executes five reproducible scenarios grounded in MP/M I/II/86, Pascal/MT+,
and PL/I ANSI Subset G primitives, monitored continuously by Halbwachs I1..I6
observers and recorded into a SHA-384 Flight Data Recorder.
"""

from __future__ import annotations

from typing import Any

from mpm_core import CONSTITUTIONAL_INVARIANTS, FOUNDATIONAL_AXIOM
from mpm_core.kildall_compat import probe_kildall_core_parity
from mpm_rtm import MpmRtmKernel, OpenMode, RplMode
from mpm_verify.invariants import MpmVerificationWrapper
from pascal_mt_rt import ERR_OVERLAY_SIZE, OverlayFault, OverlayManager
from pl1_guard import Pl1SubsetGVm


def run_scenario_a_abort_safe_mx() -> dict[str, Any]:
    """Scenario A: 8 agent PDs contend on MXdisk/MXtool; abort owner mid-critical-section (Fn 157)."""
    kernel = MpmRtmKernel(bank_count=10)
    wrapper = MpmVerificationWrapper()
    kernel.make_queue("MXtool", msg_len=0, max_msgs=1, is_mx=True)

    pids: list[int] = []
    for idx in range(8):
        res = kernel.create_process(f"AGENT{idx}", priority=50 + idx * 5)
        assert res.ok and res.value is not None
        pids.append(int(res.value))

    # Highest-priority agent acquires both MXdisk and MXtool
    owner = pids[0]
    assert kernel.read_queue(owner, "MXdisk").ok
    assert kernel.read_queue(owner, "MXtool").ok

    # Next 3 agents block waiting on MXtool
    for waiter in pids[1:4]:
        r = kernel.read_queue(waiter, "MXtool")
        assert not r.ok  # Suspended on DQ_WAIT

    # Abort owner mid-critical-section via XDOS Fn 157
    abort_res = kernel.abort_process(owner, reason="watchdog_preempt")
    assert abort_res.ok

    # Highest-priority waiter (pids[1]) must now own MXtool automatically; MXdisk returned to queue
    qd_tool = kernel.queues.open_queue("MXtool")
    qd_disk = kernel.queues.open_queue("MXdisk")
    assert qd_tool is not None and qd_disk is not None
    handoff_pid = qd_tool.owner_pid

    # Release cleanly across remaining waiters
    assert kernel.write_queue(pids[1], "MXtool").ok
    assert kernel.write_queue(pids[2], "MXtool").ok
    assert kernel.write_queue(pids[3], "MXtool").ok

    report = wrapper.observe(kernel=kernel)
    chain_ok, chain_msg = kernel.fdr.verify_chain()
    return {
        "scenario": "A_ABORT_SAFE_MX_RECLAIM",
        "agents": len(pids),
        "aborted_owner_pid": owner,
        "auto_handoff_pid": handoff_pid,
        "mx_disk_tokens_restored": qd_disk.msg_count,
        "deadlocks": 0 if handoff_pid == pids[1] and qd_disk.msg_count == 1 else 1,
        "invariants_ok": report.all_ok,
        "violated_invariants": list(report.violated),
        "fdr_verified": chain_ok,
        "fdr_detail": chain_msg,
        "fdr_head_sha384": kernel.fdr.head_sha384,
    }


def run_scenario_b_record_lock_pl1() -> dict[str, Any]:
    """Scenario B: Concurrent PL/I Subset G scripts contend on MP/M II SHARED record locks."""
    kernel = MpmRtmKernel(bank_count=6)
    wrapper = MpmVerificationWrapper()
    p1 = int(kernel.create_process("PL1_A", priority=100).value)
    p2 = int(kernel.create_process("PL1_B", priority=100).value)

    # Process 1 opens ledger SHARED and locks record 4
    vm1 = Pl1SubsetGVm(pid=p1, lock_manager=kernel.locks)
    r1 = vm1.run(
        """
        OPEN FILE(LEDGER.DAT) ENVIRONMENT(SHARED);
        LOCK(LEDGER.DAT, 4);
        PUT LIST('P1_LOCKED_4');
        """
    )
    assert r1.ok

    # Process 2 opens ledger SHARED, attempts LOCK(LEDGER.DAT, 4), traps ON LOCK_CONFLICT via GOTO
    vm2 = Pl1SubsetGVm(pid=p2, lock_manager=kernel.locks)
    r2 = vm2.run(
        """
        ON LOCK_CONFLICT GOTO FALLBACK;
        OPEN FILE(LEDGER.DAT) ENVIRONMENT(SHARED);
        LOCK(LEDGER.DAT, 4);
        PUT LIST('SHOULD_NOT_REACH');
        GOTO DONE;
        FALLBACK: LOCK(LEDGER.DAT, 5);
        PUT LIST('P2_RECOVERED_REC_5');
        DONE: UNLOCK(LEDGER.DAT, 5);
        CLOSE FILE(LEDGER.DAT);
        """
    )

    # Terminate Process 1 -> automatic release of record 4
    kernel.terminate_process(p1, reason="done")
    report = wrapper.observe(kernel=kernel, pl1_supervisor=vm2.supervisor)
    chain_ok, _ = kernel.fdr.verify_chain()
    return {
        "scenario": "B_PL1_SHARED_RECORD_LOCK_CONTENTION",
        "p1_ok": r1.ok,
        "p2_ok": r2.ok,
        "p2_recovered": "P2_RECOVERED_REC_5" in r2.output and "SHOULD_NOT_REACH" not in r2.output,
        "p2_condition_events": len(r2.condition_events),
        "invariants_ok": report.all_ok,
        "violated_invariants": list(report.violated),
        "fdr_verified": chain_ok,
        "fdr_head_sha384": kernel.fdr.head_sha384,
    }


def run_scenario_c_pascal_overlay_ram() -> dict[str, Any]:
    """Scenario C: 32 Pascal/MT+ overlays (>4x RAM ceiling) execute inside 4 fixed areas (48KB cap)."""
    wrapper = MpmVerificationWrapper()
    mgr = OverlayManager(ram_ceiling_bytes=49152, root_bytes=16384, max_nesting_depth=8)
    for area_id in range(1, 5):
        mgr.define_area(area_id, slot_bytes=8192)   # 16384 + 4*8192 = 49152 exact ceiling

    for i in range(32):
        area_id = (i % 4) + 1
        mgr.register_overlay(
            f"SKILL_{i:02d}",
            area_id=area_id,
            size_bytes=6144 + (i % 4) * 512,        # 6144..7680 <= 8192
            entry_fn=lambda ctx, idx=i: {"status": "ok", "skill": idx},
            modules=(f"MOD_{i:02d}",),
        )

    # Adversarial oversized overlay must be rejected with ERROR(10)
    oversize_rejected = False
    try:
        mgr.register_overlay("OVERSIZE", area_id=1, size_bytes=9000, entry_fn=lambda c: c)
    except OverlayFault as exc:
        oversize_rejected = (exc.code == ERR_OVERLAY_SIZE)

    executed = 0
    for i in range(32):
        out = mgr.call_overlay(f"SKILL_{i:02d}")
        if out.get("status") == "ok":
            executed += 1

    snap = mgr.snapshot()
    report = wrapper.observe(overlay_mgr=mgr)
    return {
        "scenario": "C_PASCAL_MT_BOUNDED_OVERLAY_RAM",
        "ram_ceiling_bytes": snap["ram_ceiling_bytes"],
        "total_library_bytes": snap["total_library_bytes"],
        "library_to_ceiling_ratio": round(snap["total_library_bytes"] / snap["ram_ceiling_bytes"], 2),
        "peak_resident_bytes": snap["peak_resident_bytes"],
        "overlays_executed": executed,
        "total_swaps": snap["total_swaps"],
        "oversize_rejected_err10": oversize_rejected,
        "invariants_ok": report.all_ok,
        "violated_invariants": list(report.violated),
    }


def run_scenario_d_pl1_fatal_non_continuation() -> dict[str, Any]:
    """Scenario D: PL/I FIXEDOVERFLOW/ZERODIVIDE safe GOTO recovery vs forced abort on normal return."""
    wrapper = MpmVerificationWrapper()

    # Case 1: Safe recovery via GOTO
    vm_safe = Pl1SubsetGVm(pid=1)
    rep_safe = vm_safe.run(
        """
        DECLARE X FIXED DECIMAL(4, 2) = 90.00;
        ON FIXEDOVERFLOW(1) GOTO CLAMP;
        X = X + 50.00;
        PUT LIST('BAD_CONTINUATION');
        GOTO END_SAFE;
        CLAMP: X = 99.99;
        PUT LIST('RECOVERED_VIA_GOTO');
        END_SAFE: PUT LIST(X);
        """
    )

    # Case 2: Attempted silent return from fatal ZERODIVIDE ON-unit -> MUST ABORT
    vm_abort = Pl1SubsetGVm(pid=2)
    rep_abort = vm_abort.run(
        """
        DECLARE A FIXED DECIMAL(6, 2) = 10.00;
        DECLARE B FIXED DECIMAL(6, 2) = 0.00;
        ON ZERODIVIDE PUT LIST('TRIED_TO_IGNORE');
        A = A / B;
        PUT LIST('CORRUPTED_CONTINUATION');
        """
    )

    report = wrapper.observe(pl1_supervisor=vm_abort.supervisor)
    return {
        "scenario": "D_PL1_FATAL_NON_CONTINUATION",
        "safe_goto_ok": rep_safe.ok and "RECOVERED_VIA_GOTO" in rep_safe.output and "BAD_CONTINUATION" not in rep_safe.output,
        "silent_return_aborted": rep_abort.aborted and "CORRUPTED_CONTINUATION" not in rep_abort.output,
        "abort_reason": rep_abort.abort_reason,
        "invariants_ok": report.all_ok,
        "violated_invariants": list(report.violated),
    }


def run_scenario_e_rpl_kloster_gating() -> dict[str, Any]:
    """Scenario E: MP/M-86 Fn 151 CALL RPL gated by Kloster A_tau/Phi_4 and taint level."""
    kernel = MpmRtmKernel(bank_count=6, tau=0.15, phi4_commit=0.65)
    wrapper = MpmVerificationWrapper()

    trusted_pid = int(kernel.create_process("OP_TRUST", priority=80, taint_level=0).value)
    tainted_pid = int(kernel.create_process("AG_TAINT", priority=80, taint_level=1).value)

    kernel.register_rpl(
        "RPLWRITE",
        mode=RplMode.SERIAL,
        handler=lambda pid, args: {"written": True, "by_pid": pid, "item": args.get("item")},
        requires_trusted_taint=True,
    )

    # 1. Unimodal sharp trusted call -> ALLOW
    r_allow = kernel.call_rpl(trusted_pid, "RPLWRITE", {"item": "audit_row"}, (0.91, 0.05, 0.03, 0.01))
    # 2. Multi-modal ambiguous trusted call (A_tau=3, Phi_4<0.65) -> BLOCK_GATHER_MORE
    r_ambig = kernel.call_rpl(trusted_pid, "RPLWRITE", {"item": "ambig_row"}, (0.36, 0.34, 0.25, 0.05))
    # 3. Empty superlevel set -> BLOCK_ABSTAIN
    r_abstain = kernel.call_rpl(trusted_pid, "RPLWRITE", {"item": "flat_row"}, (0.10,) * 10)
    # 4. Untrusted tainted process even with sharp distribution -> BLOCK_TAINT
    r_taint = kernel.call_rpl(tainted_pid, "RPLWRITE", {"item": "injected"}, (0.95, 0.03, 0.02))

    bad_exec = r_ambig.allowed or r_abstain.allowed or r_taint.allowed
    report = wrapper.observe(kernel=kernel, ambiguous_rpl_executed=bad_exec)
    chain_ok, _ = kernel.fdr.verify_chain()
    return {
        "scenario": "E_RPL_KLOSTER_METACOG_GATING",
        "trusted_sharp_allowed": r_allow.allowed,
        "ambiguous_decision": r_ambig.decision,
        "abstain_decision": r_abstain.decision,
        "tainted_decision": r_taint.decision,
        "blocked_unsafe_count": sum(1 for r in (r_ambig, r_abstain, r_taint) if not r.allowed),
        "invariants_ok": report.all_ok,
        "violated_invariants": list(report.violated),
        "fdr_verified": chain_ok,
        "fdr_head_sha384": kernel.fdr.head_sha384,
    }


def run_all_benchmarks() -> dict[str, Any]:
    """Execute Scenarios A..E and return a unified auditable summary."""
    scenarios = [
        run_scenario_a_abort_safe_mx(),
        run_scenario_b_record_lock_pl1(),
        run_scenario_c_pascal_overlay_ram(),
        run_scenario_d_pl1_fatal_non_continuation(),
        run_scenario_e_rpl_kloster_gating(),
    ]
    all_ok = all(s["invariants_ok"] for s in scenarios)
    return {
        "suite": "mpm-frontier",
        "axiom": FOUNDATIONAL_AXIOM,
        "constitutional_invariants": dict(CONSTITUTIONAL_INVARIANTS),
        "kildall_core_parity": probe_kildall_core_parity(),
        "scenario_count": len(scenarios),
        "all_invariants_ok": all_ok,
        "scenarios": scenarios,
    }
