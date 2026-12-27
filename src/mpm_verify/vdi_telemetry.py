"""15-Bit Integer GSX / GEM VDI Telemetry Renderer for mpm-frontier.

Emits verified integer NDC (0..32767) display lists visualizing:
  - MP/M RTM process descriptors, priorities, and MX queue ownership
  - Pascal/MT+ overlay areas vs fixed RAM ceiling bar
  - PL/I Subset G ON-condition supervision events & Halbwachs I1..I6 status

Output is directly renderable by both mpm-frontier/ui/vdi_canvas.js and
kildall-frontier/ui/vdi_canvas.js without coordinate translation.
"""

from __future__ import annotations

from typing import Any

from mpm_core.vdi_ndc import (
    COLOR_ACCENT,
    COLOR_ALERT,
    COLOR_CYAN,
    COLOR_INK,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_WARN,
    STYLE_DASH,
    STYLE_SOLID,
    VdiDisplayList,
    verify_vdi_stream,
)


def render_system_telemetry_vdi(
    benchmark_report: dict[str, Any],
    *,
    device_id: str = "vdi01:",
) -> dict[str, Any]:
    """Compile benchmark telemetry into a verified 15-bit integer GSX/GEM VDI frame."""
    dl = VdiDisplayList(device_id=device_id, clear=True)

    # Outer monochrome/editorial frame
    dl.v_pline([(800, 800), (31967, 800), (31967, 31967), (800, 31967), (800, 800)], color=COLOR_MUTED)
    dl.v_pline([(800, 29000), (31967, 29000)], color=COLOR_PRIMARY)
    dl.v_gtext(1500, 30500, "MPM-FRONTIER :: MP/M I/II/86 + PASCAL/MT+ + PL/I SUBSET G", color=COLOR_PRIMARY, scale=2)
    status_txt = "HALBWACHS I1..I6: ALL OK" if benchmark_report.get("all_invariants_ok") else "HALBWACHS: VIOLATION"
    status_col = COLOR_ACCENT if benchmark_report.get("all_invariants_ok") else COLOR_ALERT
    dl.v_gtext(31200, 30500, status_txt, color=status_col, scale=1, align=2)

    # Panel 1 (Top-Left): Halbwachs P' = P -> B Scenario Verdict Matrix
    dl.v_pline([(1400, 15800), (16000, 15800), (16000, 28200), (1400, 28200), (1400, 15800)], color=COLOR_MUTED)
    dl.v_gtext(2000, 27000, "SCENARIO VERIFICATION MATRIX (A..E)", color=COLOR_CYAN, scale=1)

    scenarios = benchmark_report.get("scenarios", [])
    y = 25000
    for sc in scenarios[:5]:
        ok = bool(sc.get("invariants_ok", False))
        name = str(sc.get("scenario", "UNKNOWN"))[:30]
        dl.v_bar(2000, y - 420, 2600, y + 420, color=COLOR_PRIMARY if ok else COLOR_ALERT)
        dl.v_gtext(3100, y, name, color=COLOR_INK, scale=1)
        dl.v_gtext(15400, y, "PASS" if ok else "FAIL", color=COLOR_PRIMARY if ok else COLOR_ALERT, scale=1, align=2)
        y -= 2000

    # Panel 2 (Top-Right): Pascal/MT+ Fixed-RAM Overlay Budget vs Library Footprint
    dl.v_pline([(16800, 15800), (31367, 15800), (31367, 28200), (16800, 28200), (16800, 15800)], color=COLOR_MUTED)
    dl.v_gtext(17400, 27000, "PASCAL/MT+ 48KB FIXED-RAM OVERLAY CEILING", color=COLOR_CYAN, scale=1)
    sc_c = next((s for s in scenarios if "OVERLAY" in str(s.get("scenario", ""))), {})
    ceil_b = max(1, int(sc_c.get("ram_ceiling_bytes", 49152)))
    peak_b = int(sc_c.get("peak_resident_bytes", 47104))
    lib_b = int(sc_c.get("total_library_bytes", 220000))
    ratio = min(1.0, peak_b / ceil_b)
    bar_x0, bar_x1 = 17600, 30400
    bar_span = bar_x1 - bar_x0
    dl.v_pline([(bar_x0, 21500), (bar_x1, 21500), (bar_x1, 24000), (bar_x0, 24000), (bar_x0, 21500)], color=COLOR_INK)
    dl.v_bar(bar_x0 + 120, 21620, bar_x0 + int(bar_span * ratio) - 120, 23880, color=COLOR_ACCENT)
    dl.v_pline([(bar_x1, 20600), (bar_x1, 24800)], color=COLOR_WARN, style=STYLE_DASH)
    dl.v_gtext(17600, 20000, f"PEAK RESIDENT: {peak_b} B / {ceil_b} B CEILING", color=COLOR_INK, scale=1)
    dl.v_gtext(17600, 18200, f"TOTAL OVERLAY LIB: {lib_b} B ({round(lib_b / ceil_b, 2)}x CEILING)", color=COLOR_PRIMARY, scale=1)
    dl.v_gtext(17600, 16600, f"ERR(10) OVERSIZE REJECTED: {sc_c.get('oversize_rejected_err10', False)}", color=COLOR_WARN, scale=1)

    # Panel 3 (Bottom-Left): MP/M Abort-Safe MX & RPL Kloster Gating
    dl.v_pline([(1400, 1600), (16000, 1600), (16000, 14800), (1400, 14800), (1400, 1600)], color=COLOR_MUTED)
    dl.v_gtext(2000, 13600, "MP/M II/86 MX QUEUES & RPL FN 151 GATE", color=COLOR_CYAN, scale=1)
    sc_a = next((s for s in scenarios if "MX_RECLAIM" in str(s.get("scenario", ""))), {})
    sc_e = next((s for s in scenarios if "RPL_KLOSTER" in str(s.get("scenario", ""))), {})
    dl.v_gtext(2000, 11400, f"ABORTED OWNER PID: {sc_a.get('aborted_owner_pid', '-')} -> HANDOFF PID: {sc_a.get('auto_handoff_pid', '-')}", color=COLOR_INK, scale=1)
    dl.v_gtext(2000, 9400, f"MX DEADLOCKS: {sc_a.get('deadlocks', 0)}  |  MXDISK TOKENS: {sc_a.get('mx_disk_tokens_restored', 1)}", color=COLOR_PRIMARY, scale=1)
    dl.v_gtext(2000, 7200, f"RPL TRUSTED SHARP ALLOW: {sc_e.get('trusted_sharp_allowed', False)}", color=COLOR_PRIMARY, scale=1)
    dl.v_gtext(2000, 5200, f"RPL BLOCKED (AMBIG/ABSTAIN/TAINT): {sc_e.get('blocked_unsafe_count', 0)}/3", color=COLOR_ACCENT, scale=1)
    dl.v_gtext(2000, 3000, f"FDR HEAD: {str(sc_a.get('fdr_head_sha384', ''))[:24]}...", color=COLOR_MUTED, scale=1)

    # Panel 4 (Bottom-Right): PL/I Subset G ON-Condition & Lock Architecture
    dl.v_pline([(16800, 1600), (31367, 1600), (31367, 14800), (16800, 14800), (16800, 1600)], color=COLOR_MUTED)
    dl.v_gtext(17400, 13600, "PL/I SUBSET G ON-CONDITION SUPERVISOR", color=COLOR_CYAN, scale=1)
    sc_b = next((s for s in scenarios if "RECORD_LOCK" in str(s.get("scenario", ""))), {})
    sc_d = next((s for s in scenarios if "FATAL_NON_CONTINUATION" in str(s.get("scenario", ""))), {})
    dl.v_gtext(17400, 11400, f"SHARED LOCK RECOVERY: {sc_b.get('p2_recovered', False)}", color=COLOR_PRIMARY, scale=1)
    dl.v_gtext(17400, 9400, f"FATAL GOTO RECOVERY: {sc_d.get('safe_goto_ok', False)}", color=COLOR_PRIMARY, scale=1)
    dl.v_gtext(17400, 7400, f"SILENT RETURN FORCED ABORT: {sc_d.get('silent_return_aborted', False)}", color=COLOR_WARN, scale=1)
    dl.v_gtext(17400, 5200, "AXIOM: measurement != evidence != belief != action", color=COLOR_INK, scale=1)
    dl.v_gtext(17400, 3000, "ADVISORY ONLY | ZERO PROPRIETARY DRI CODE", color=COLOR_MUTED, scale=1)

    ops = dl.finalize()
    ok, msg = verify_vdi_stream(ops)
    return {
        "device_id": device_id,
        "verified": ok,
        "verify_detail": msg,
        "op_count": len(ops),
        "vdi_sha384": dl.sha384(),
        "ops": ops,
    }
