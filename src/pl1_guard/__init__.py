"""Pillar 3 (pl1_guard): Clean-room PL/I ANSI Subset G ON-Condition Supervisor VM.

Derived from Digital Research PL/I Language Reference Manual (Oct 1982) and
Programmer's Guide (Dec 1982):
  - Dynamically scoped ON-condition stack (ON, SIGNAL, REVERT, ONCODE, ONFILE)
  - Mandatory fatal arithmetic & safety non-continuation (p. 104)
  - Exact FIXED DECIMAL(p, q) arithmetic & PICTURE formatting
  - AREA-bounded BASED(ptr) allocation (zero cross-bank pointer escape)
  - Executable Subset G VM wired to MP/M II LOCK/UNLOCK & Pascal/MT+ overlays
"""

from __future__ import annotations

from pl1_guard.area_storage import AreaCell, BasedPointer, StorageArea
from pl1_guard.conditions import (
    COND_BUDGET_EXCEEDED,
    COND_ENDFILE,
    COND_ENDPAGE,
    COND_EPISTEMIC_AMBIGUITY,
    COND_ERROR,
    COND_FIXEDOVERFLOW,
    COND_KEY,
    COND_LOCK_CONFLICT,
    COND_OVERFLOW,
    COND_TAINT_VIOLATION,
    COND_UNDEFINEDFILE,
    COND_UNDERFLOW,
    COND_ZERODIVIDE,
    FATAL_CONDITIONS,
    ConditionSupervisor,
    Pl1ConditionSignal,
    Pl1FatalAbort,
    Pl1GotoTransfer,
)
from pl1_guard.subset_g_vm import Pl1ExecutionReport, Pl1SubsetGVm
from pl1_guard.types_decimal import FixedDecimal, PictureSpec

__all__ = [
    "COND_ERROR",
    "COND_FIXEDOVERFLOW",
    "COND_OVERFLOW",
    "COND_UNDERFLOW",
    "COND_ZERODIVIDE",
    "COND_ENDFILE",
    "COND_ENDPAGE",
    "COND_KEY",
    "COND_UNDEFINEDFILE",
    "COND_EPISTEMIC_AMBIGUITY",
    "COND_TAINT_VIOLATION",
    "COND_LOCK_CONFLICT",
    "COND_BUDGET_EXCEEDED",
    "FATAL_CONDITIONS",
    "Pl1ConditionSignal",
    "Pl1GotoTransfer",
    "Pl1FatalAbort",
    "ConditionSupervisor",
    "FixedDecimal",
    "PictureSpec",
    "AreaCell",
    "BasedPointer",
    "StorageArea",
    "Pl1ExecutionReport",
    "Pl1SubsetGVm",
]
