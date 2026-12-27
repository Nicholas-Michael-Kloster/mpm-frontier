"""Layer 0 mpm_core tests + live cross-repository kildall_core parity tests."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from mpm_core import (
    CONSTITUTIONAL_INVARIANTS,
    AccessManagerBTree,
    NeverObserver,
    PreDelay,
    Sha384FlightDataRecorder,
    SinceObserver,
    VdiDisplayList,
    VerificationWrapper,
    WatchingGuard,
    accessible_volume,
    evaluate_metacog_gate,
    kloster_jensen_disagreement,
    quartic_sharpness,
    shannon_entropy,
    verify_vdi_stream,
)
from mpm_core.kildall_compat import probe_kildall_core_parity


def test_constitutional_invariants_locked() -> None:
    assert CONSTITUTIONAL_INVARIANTS["advisory_only"] is True
    assert CONSTITUTIONAL_INVARIANTS["clinical_action_authorized"] is False
    assert CONSTITUTIONAL_INVARIANTS["cure_claim"] is False
    assert CONSTITUTIONAL_INVARIANTS["wet_lab_validation_required"] is True
    assert CONSTITUTIONAL_INVARIANTS["sentience_claimed"] is False
    assert CONSTITUTIONAL_INVARIANTS["zoe_clone_claimed"] is False
    assert CONSTITUTIONAL_INVARIANTS["l5_agi_qualified"] is False
    assert CONSTITUTIONAL_INVARIANTS["flight_control_authorized"] is False


def test_halbwachs_primitives_and_pre_delay() -> None:
    pre = PreDelay(initial=0)
    assert pre.step(10) == 0
    assert pre.step(20) == 10
    assert pre.tick == 2

    obs = NeverObserver("no_fault")
    assert obs.observe(False, 1) is True
    assert obs.observe(True, 2) is False
    assert obs.first_violation_tick == 2

    since = SinceObserver("locked_since_open")
    assert since.observe(True, True) is True
    assert since.observe(True, False) is True
    assert since.observe(False, False) is False

    wrap = VerificationWrapper(("I1", "I2"), guard=WatchingGuard("g", "NOMINAL", "HOLD"))
    r1 = wrap.check(1, {"I1": False, "I2": False})
    assert r1.all_ok and not r1.preempted
    r2 = wrap.check(2, {"I1": True, "I2": False}, abort_cond=True, abort_reason="fault")
    assert not r2.all_ok and r2.preempted and r2.violated == ("I1",)


def test_metacog_exact_identities() -> None:
    p = (0.85, 0.10, 0.03, 0.02)
    assert accessible_volume(p, 0.15) == 1
    assert accessible_volume(p, 0.10) == 1   # Strict > inequality
    assert abs(quartic_sharpness(p) - sum(v ** 4 for v in p) ** 0.25) < 1e-12
    assert shannon_entropy(p) > 0.0
    assert evaluate_metacog_gate(p, tau=0.15, phi4_commit=0.65).decision == "ANSWER"
    assert evaluate_metacog_gate((0.40, 0.35, 0.25), tau=0.15).decision == "GATHER_MORE"
    assert evaluate_metacog_gate((0.10,) * 10, tau=0.15).decision == "ABSTAIN"

    assert kloster_jensen_disagreement((p, p), "shannon") == 0.0
    assert kloster_jensen_disagreement((p, (0.10, 0.80, 0.05, 0.05)), "quadratic") > 0.0


def test_fdr_btree_and_tamper_detection() -> None:
    bt: AccessManagerBTree[int, str] = AccessManagerBTree(min_degree=2)
    for k in (50, 10, 40, 20, 30, 60, 5):
        bt.addkey(k, f"v{k}")
    assert bt.nokeys() == 7
    assert bt.frskey() == (5, "v5")
    assert bt.nxtkey() == (10, "v10")
    assert bt.laskey() == (60, "v60")
    assert bt.prvkey() == (50, "v50")
    assert bt.range_query(10, 40) == [(10, "v10"), (20, "v20"), (30, "v30"), (40, "v40")]
    assert bt.delkey(30) is True
    assert bt.getkey(30) is None

    fdr = Sha384FlightDataRecorder("fdr::test:")
    fdr.record("A", {"x": 1})
    fdr.record("B", {"x": 2})
    ok, _ = fdr.verify_chain()
    assert ok

    cap = fdr.export_capsule()
    cap["records"][1]["payload"]["x"] = 999
    tampered = Sha384FlightDataRecorder.from_capsule(cap)
    ok_t, _ = tampered.verify_chain()
    assert not ok_t


def test_vdi_display_list_15bit_ndc() -> None:
    dl = VdiDisplayList("vdi01:")
    dl.vs_clip(True, 0, 0, 32767, 32767)
    dl.v_pline([(100, 100), (32000, 31000)], clip_to_rect=True)
    dl.v_bar(1000, 1000, 5000, 4000)
    dl.v_gtext(1200, 30000, "MPM-FRONTIER")
    ops = dl.finalize()
    ok, msg = verify_vdi_stream(ops)
    assert ok, msg
    assert len(dl.sha384()) == 96


def test_kildall_core_live_parity_when_present() -> None:
    kf_src = Path("/home/cowboy/research/kildall-frontier/src")
    added = False
    if kf_src.is_dir() and str(kf_src) not in sys.path:
        sys.path.insert(0, str(kf_src))
        added = True
    try:
        res = probe_kildall_core_parity()
        assert res["parity_ok"] is True
        if kf_src.is_dir():
            assert res["kildall_core_present"] is True
            assert all(res["checks"].values())
    finally:
        if added:
            sys.path.remove(str(kf_src))


def test_dri_spec_catalog_constants_load() -> None:
    cat_path = Path(__file__).resolve().parents[1] / "specs" / "dri_spec_catalog.json"
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    assert len(data["sources"]) == 19
    assert data["verified_constants"]["mpm_bdos_xdos"]["CALL_RPL"] == 151
    assert data["verified_constants"]["mpm_bdos_xdos"]["LOCK_RECORD"] == 42
    assert data["verified_constants"]["mpm_bdos_xdos"]["ABORT_SPECIFIED_PROCESS"] == 157
    assert data["verified_constants"]["pascal_mt"]["max_overlays"] == 255
    assert data["verified_constants"]["pascal_mt"]["max_overlay_areas"] == 15
    assert data["verified_constants"]["pl1_subset_g"]["error_group_a"]["FILE_NOT_OPEN"] == 15
