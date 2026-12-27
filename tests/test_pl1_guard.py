"""Pillar 3 (pl1_guard) unit & integration tests."""

from __future__ import annotations

from decimal import Decimal
import pytest

from mpm_rtm import RecordLockManager
from pascal_mt_rt import OverlayManager
from pl1_guard import (
    COND_ERROR,
    COND_FIXEDOVERFLOW,
    COND_ZERODIVIDE,
    ConditionSupervisor,
    FixedDecimal,
    PictureSpec,
    Pl1ConditionSignal,
    Pl1FatalAbort,
    Pl1GotoTransfer,
    Pl1SubsetGVm,
    StorageArea,
)


def test_fixed_decimal_and_picture_formatting() -> None:
    x = FixedDecimal.from_value("12.34", precision=6, scale=2)
    y = FixedDecimal.from_value("0.66", precision=6, scale=2)
    assert (x + y).value == Decimal("13.00")

    with pytest.raises(Pl1ConditionSignal) as ovf:
        _ = FixedDecimal.from_value("9999.99", precision=6, scale=2) + FixedDecimal.from_value("1.00", precision=6, scale=2)
    assert ovf.value.condition == COND_FIXEDOVERFLOW and ovf.value.subcode == 1

    with pytest.raises(Pl1ConditionSignal) as zdiv:
        _ = x / FixedDecimal.from_value("0.00", precision=6, scale=2)
    assert zdiv.value.condition == COND_ZERODIVIDE and zdiv.value.subcode == 1

    pic = PictureSpec("$ZZ,ZZ9.99")
    assert pic.format_decimal(FixedDecimal.from_value("1234.50", 8, 2)) == "$ 1,234.50"

    with pytest.raises(Pl1ConditionSignal) as bad_pic:
        PictureSpec("INVALID!")
    assert bad_pic.value.condition == COND_ERROR and bad_pic.value.subcode == 6


def test_area_bounded_based_pointer_isolation() -> None:
    area_a = StorageArea("BANK_A", capacity_bytes=64)
    area_b = StorageArea("BANK_B", capacity_bytes=64)
    p1 = area_a.allocate(32, {"k": 1})
    p2 = area_a.allocate(32, {"k": 2})
    assert area_a.deref(p1)["k"] == 1
    assert area_a.free_bytes == 0

    # Exhaustion raises ERROR(7)
    with pytest.raises(Pl1ConditionSignal) as exh:
        area_a.allocate(8, "overflow")
    assert exh.value.condition == COND_ERROR and exh.value.subcode == 7

    # Cross-AREA escape rejected
    with pytest.raises(Pl1ConditionSignal) as esc:
        area_b.deref(p1)
    assert esc.value.condition == COND_ERROR and esc.value.subcode == 7

    # Free and reject dangling deref
    area_a.free(p2)
    assert area_a.free_bytes == 32
    with pytest.raises(Pl1ConditionSignal):
        area_a.deref(p2)


def test_dynamic_on_stack_revert_and_fatal_non_continuation() -> None:
    sup = ConditionSupervisor()
    called: list[str] = []

    sup.register_on(COND_ERROR, lambda code, _: (_ for _ in ()).throw(Pl1GotoTransfer("OUTER_REC")), subcode=0)
    sup.push_frame()
    sup.register_on(COND_ERROR, lambda code, _: called.append(f"inner_{code}"), subcode=15)

    # Inner handler returns normally on fatal ERROR(15) -> must force Pl1FatalAbort
    with pytest.raises(Pl1FatalAbort):
        sup.signal(COND_ERROR, 15, detail="closed file")
    assert called == ["inner_15"]
    assert sup.oncode() == 15

    # REVERT inner override -> outer wildcard subcode 0 GOTO handler takes over
    assert sup.revert(COND_ERROR, 15) is True
    with pytest.raises(Pl1GotoTransfer) as gt:
        sup.signal(COND_ERROR, 15, detail="closed file")
    assert gt.value.label == "OUTER_REC"


def test_subset_g_vm_lock_and_overlay_integration() -> None:
    locks = RecordLockManager()
    ov_mgr = OverlayManager(ram_ceiling_bytes=49152, root_bytes=16384)
    ov_mgr.define_area(1, 8192)
    ov_mgr.register_overlay("AUDIT1", area_id=1, size_bytes=4096, entry_fn=lambda c: {"status": "audited"})

    vm = Pl1SubsetGVm(pid=7, lock_manager=locks, overlay_manager=ov_mgr)
    rep = vm.run(
        """
        DECLARE BAL FIXED DECIMAL(6, 2) = 50.00;
        OPEN FILE(ACCT.DAT) ENVIRONMENT(SHARED);
        LOCK(ACCT.DAT, 2);
        OVERLAY(AUDIT1);
        BAL = BAL + 12.25;
        PUT LIST(BAL);
        UNLOCK(ACCT.DAT, 2);
        CLOSE FILE(ACCT.DAT);
        """
    )
    assert rep.ok and not rep.aborted
    assert rep.variables["BAL"] == "62.25"
    assert "OVERLAY:AUDIT1:audited" in rep.output
    assert "62.25" in rep.output

    # Locking unopened file signals ERROR(15)
    vm_err = Pl1SubsetGVm(pid=8, lock_manager=locks)
    rep_err = vm_err.run(
        """
        ON ERROR(15) GOTO HANDLED_15;
        LOCK(NO_SUCH.DAT, 0);
        PUT LIST('UNREACHABLE');
        GOTO END_15;
        HANDLED_15: PUT LIST(ONCODE());
        END_15: PUT LIST('RECOVERED');
        """
    )
    assert rep_err.ok and "15" in rep_err.output and "RECOVERED" in rep_err.output
    assert "UNREACHABLE" not in rep_err.output
