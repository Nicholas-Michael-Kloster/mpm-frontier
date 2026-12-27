"""Pillar 2 (pascal_mt_rt) unit tests."""

from __future__ import annotations

from decimal import Decimal
import pytest

from pascal_mt_rt import (
    BcdFixed,
    DirectInterruptCallError,
    ERR_ARRAY_SUBRANGE,
    ERR_DIV_ZERO,
    ERR_OVERLAY_NESTING,
    ERR_OVERLAY_SIZE,
    InterruptBudgetExceeded,
    InterruptVectorTable,
    ModuleLinker,
    ModuleSpec,
    OverlayFault,
    OverlayManager,
    PascalRuntimeError,
    RomRamGuard,
    RomWriteFault,
    RuntimeGuard,
    clrbit,
    setbit,
    shl,
    shr,
    tstbit,
)


def test_module_linker_7char_externals_and_cycle_detection() -> None:
    linker = ModuleLinker()
    linker.register_module(ModuleSpec("ROOT", exports=("INIT_KERNEL",), externals=("COMPUTE",)))
    linker.register_module(ModuleSpec("MATH", exports=("COMPUTE_V1",), externals=()))
    res = linker.link()
    assert res["ok"] is True

    # 7-character collision rejected
    with pytest.raises(ValueError, match="7-char external symbol collision"):
        linker.register_module(ModuleSpec("DUP", exports=("COMPUTE_V2",)))

    # Cycle detection
    cyc = ModuleLinker()
    cyc.register_module(ModuleSpec("A", exports=("SYM_A",), externals=("SYM_B",)))
    cyc.register_module(ModuleSpec("B", exports=("SYM_B",), externals=("SYM_A",)))
    cyc_res = cyc.link()
    assert cyc_res["ok"] is False and len(cyc_res["cycles"]) >= 1


def test_overlay_manager_same_area_swap_and_faults() -> None:
    mgr = OverlayManager(ram_ceiling_bytes=49152, root_bytes=16384, max_nesting_depth=3)
    mgr.define_area(1, 8192)
    mgr.define_area(2, 8192)

    def ov_b(ctx: dict) -> dict:
        ctx["_root"]["visited_b"] = True
        return {"from": "B"}

    def ov_a(ctx: dict) -> dict:
        # Same-area overlay call (A -> B -> restores A on return)
        sub = ctx["_manager"].call_overlay("OV_B")
        return {"from": "A", "sub": sub}

    mgr.register_overlay("OV_A", area_id=1, size_bytes=6000, entry_fn=ov_a)
    mgr.register_overlay("OV_B", area_id=1, size_bytes=5500, entry_fn=ov_b)

    out = mgr.call_overlay("OV_A")
    assert out["from"] == "A" and out["sub"]["from"] == "B"
    assert mgr.areas[1].active_overlay == "OV_A"
    assert mgr.root_state["visited_b"] is True
    assert mgr.verify_bounds()

    # Oversized overlay fails with ERROR(10)
    with pytest.raises(OverlayFault) as exc_sz:
        mgr.register_overlay("TOO_BIG", area_id=1, size_bytes=9000, entry_fn=lambda c: c)
    assert exc_sz.value.code == ERR_OVERLAY_SIZE

    # Nesting overflow fails with ERROR(11)
    mgr.register_overlay("REC", area_id=2, size_bytes=1024, entry_fn=lambda c: c["_manager"].call_overlay("REC"))
    with pytest.raises(OverlayFault) as exc_nest:
        mgr.call_overlay("REC")
    assert exc_nest.value.code == ERR_OVERLAY_NESTING


def test_rom_ram_isolation_and_interrupt_vectors() -> None:
    guard = RomRamGuard({"tau": 0.15, "policy": "FAIL_CLOSED"})
    assert guard.read_rom("policy") == "FAIL_CLOSED"
    with pytest.raises(RomWriteFault):
        guard.write_rom("policy", "ALLOW_ALL")
    guard.write_ram("scratch", 42)
    assert guard.read_ram("scratch") == 42

    ivt = InterruptVectorTable()
    ivt.register_file["HL"] = 0x1234

    def isr_tick(regs: dict[str, int], ev: dict) -> int:
        regs["HL"] = 0x9999   # Must be restored on exit
        return 8

    ivt.bind(1, "TICK_ISR", isr_tick, max_steps=16)

    with pytest.raises(DirectInterruptCallError):
        ivt.call_from_user_code(1)

    res = ivt.raise_hardware_interrupt(1, {"tick": 1})
    assert res["handled"] is True
    assert ivt.register_file["HL"] == 0x1234
    assert ivt.interrupts_enabled is True

    ivt.bind(2, "SLOW_ISR", lambda regs, ev: 99, max_steps=16)
    with pytest.raises(InterruptBudgetExceeded):
        ivt.raise_hardware_interrupt(2, {})
    assert ivt.interrupts_enabled is True


def test_bcd_bit_ops_and_chk_err_guards() -> None:
    a = BcdFixed.from_str("0.1000", scale=4)
    b = BcdFixed.from_str("0.2000", scale=4)
    c = BcdFixed.from_str("0.3000", scale=4)
    assert (a + b).value == c.value == Decimal("0.3000")

    with pytest.raises(PascalRuntimeError) as div_exc:
        _ = a / BcdFixed.from_str("0.0000", scale=4)
    assert div_exc.value.code == ERR_DIV_ZERO

    mask = 0
    mask = setbit(mask, 3)
    assert tstbit(mask, 3) is True
    mask = clrbit(mask, 3)
    assert tstbit(mask, 3) is False
    assert shl(1, 4) == 16 and shr(16, 4) == 1

    rg = RuntimeGuard(range_check=True)
    assert rg.chk_range(5, 0, 10) == 5
    with pytest.raises(PascalRuntimeError) as rng_exc:
        rg.chk_range(11, 0, 10)
    assert rng_exc.value.code == ERR_ARRAY_SUBRANGE
