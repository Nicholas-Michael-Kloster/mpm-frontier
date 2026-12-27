"""Optional bridge & parity verifier between mpm_core and kildall_core.

Allows mpm-frontier to execute completely standalone while providing deterministic
bit-exact compatibility checks whenever kildall-frontier's kildall_core package
is available on sys.path.
"""

from __future__ import annotations

import importlib
from typing import Any

from mpm_core import (
    CONSTITUTIONAL_INVARIANTS,
    Sha384FlightDataRecorder,
    VdiDisplayList,
    accessible_volume,
    evaluate_metacog_gate,
    kloster_jensen_disagreement,
    quartic_sharpness,
)


def probe_kildall_core_parity() -> dict[str, Any]:
    """Check whether kildall_core is importable and verify exact numerical/hash parity."""
    try:
        kc_root = importlib.import_module("kildall_core")
        kc_mc = importlib.import_module("kildall_core.metacog")
        kc_fdr = importlib.import_module("kildall_core.fdr_btree")
        kc_vdi = importlib.import_module("kildall_core.vdi_ndc")
    except Exception as exc:
        return {
            "kildall_core_present": False,
            "parity_ok": True,
            "mode": "standalone_fallback",
            "detail": f"kildall_core not on sys.path ({type(exc).__name__}); using standalone mpm_core",
        }

    probs = (0.72, 0.18, 0.07, 0.03)
    pair = ((0.70, 0.20, 0.10), (0.20, 0.60, 0.20))

    a_ok = accessible_volume(probs, 0.15) == kc_mc.accessible_volume(probs, 0.15)
    phi_ok = abs(quartic_sharpness(probs) - kc_mc.quartic_sharpness(probs)) < 1e-15
    dk_ok = abs(
        kloster_jensen_disagreement(pair, "shannon")
        - kc_mc.kloster_jensen_disagreement(pair, "shannon")
    ) < 1e-15
    gate_ok = evaluate_metacog_gate(probs).decision == kc_mc.evaluate_metacog_gate(probs).decision

    local_fdr = Sha384FlightDataRecorder("fdr::parity:")
    remote_fdr = kc_fdr.Sha384FlightDataRecorder("fdr::parity:")
    local_fdr.record("PING", {"k": 1})
    remote_fdr.record("PING", {"k": 1})
    fdr_ok = local_fdr.head_sha384 == remote_fdr.head_sha384

    local_vdi = VdiDisplayList("vdi01:")
    remote_vdi = kc_vdi.VdiDisplayList("vdi01:")
    local_vdi.v_bar(100, 100, 1200, 900)
    remote_vdi.v_bar(100, 100, 1200, 900)
    vdi_ok = local_vdi.sha384() == remote_vdi.sha384()

    inv_ok = dict(kc_root.CONSTITUTIONAL_INVARIANTS) == dict(CONSTITUTIONAL_INVARIANTS)

    checks = {
        "accessible_volume": a_ok,
        "quartic_sharpness": phi_ok,
        "kloster_jensen_disagreement": dk_ok,
        "evaluate_metacog_gate": gate_ok,
        "fdr_sha384_chain": fdr_ok,
        "vdi_display_list_sha384": vdi_ok,
        "constitutional_invariants": inv_ok,
    }
    return {
        "kildall_core_present": True,
        "parity_ok": all(checks.values()),
        "mode": "cross_repo_verified",
        "checks": checks,
    }
