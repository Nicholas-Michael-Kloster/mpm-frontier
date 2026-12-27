"""Pillar 2 (pascal_mt_rt): Clean-room Pascal/MT+ Modular Overlay & Real-Time Runtime.

Derived from Digital Research Pascal/MT+ Language Reference Manual (Feb 1983)
and CP/M Programmer's Guide (Mar 1983):
  - Separate compilation MODULE / EXTERNAL / MODEND graph + Table 2-2 options
  - 15-Area / 255-Overlay bounded fixed-RAM manager with deterministic swaps
  - ROM-vs-RAM segment isolation & PROCEDURE INTERRUPT [0..7] vector dispatcher
  - Exact BCD fixed-point arithmetic, TSTBIT/SETBIT/CLRBIT, and @CHK/@ERR guards
"""

from __future__ import annotations

from pascal_mt_rt.bcd_checks import (
    ERR_ARRAY_SUBRANGE,
    ERR_DIV_ZERO,
    ERR_FP_OVERFLOW,
    ERR_FP_UNDERFLOW,
    ERR_HEAP_OVERFLOW,
    ERR_STRING_OVERFLOW,
    ERR_TRANSCENDENTAL,
    BcdFixed,
    PascalRuntimeError,
    RuntimeGuard,
    clrbit,
    setbit,
    shl,
    shr,
    tstbit,
)
from pascal_mt_rt.interrupts import (
    DirectInterruptCallError,
    InterruptBudgetExceeded,
    InterruptVectorTable,
    RomRamGuard,
    RomWriteFault,
)
from pascal_mt_rt.modules import CompilerOptions, ModuleLinker, ModuleSpec
from pascal_mt_rt.overlays import (
    ERR_OVERLAY_NESTING,
    ERR_OVERLAY_SIZE,
    MAX_OVERLAY_AREAS,
    MAX_OVERLAYS,
    OverlayArea,
    OverlayFault,
    OverlayManager,
    OverlaySpec,
)

__all__ = [
    "CompilerOptions",
    "ModuleSpec",
    "ModuleLinker",
    "MAX_OVERLAYS",
    "MAX_OVERLAY_AREAS",
    "ERR_OVERLAY_SIZE",
    "ERR_OVERLAY_NESTING",
    "OverlayArea",
    "OverlaySpec",
    "OverlayFault",
    "OverlayManager",
    "RomWriteFault",
    "DirectInterruptCallError",
    "InterruptBudgetExceeded",
    "RomRamGuard",
    "InterruptVectorTable",
    "ERR_DIV_ZERO",
    "ERR_HEAP_OVERFLOW",
    "ERR_STRING_OVERFLOW",
    "ERR_ARRAY_SUBRANGE",
    "ERR_FP_UNDERFLOW",
    "ERR_FP_OVERFLOW",
    "ERR_TRANSCENDENTAL",
    "PascalRuntimeError",
    "BcdFixed",
    "RuntimeGuard",
    "tstbit",
    "setbit",
    "clrbit",
    "shl",
    "shr",
]
