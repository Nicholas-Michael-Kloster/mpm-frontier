"""PL/I ANSI Subset G AREA-Bounded BASED(ptr) Storage & Pointer Isolation.

Primary-source grounding:
  - PL1_Language_Reference_Manual_Oct82.pdf (BASED, POINTER, ADDR, ALLOCATE,
    FREE, AREA, Table 9-1 ERROR(7) Free Space Exhausted)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pl1_guard.conditions import COND_ERROR, Pl1ConditionSignal


@dataclass(frozen=True)
class BasedPointer:
    """Typed pointer strictly bound to a single StorageArea (zero cross-bank escape)."""

    area_id: str
    offset: int
    size_bytes: int
    generation: int


@dataclass
class AreaCell:
    offset: int
    size_bytes: int
    generation: int
    value: Any
    allocated: bool = True


class StorageArea:
    """Fixed-capacity PL/I AREA preventing out-of-bounds or cross-arena pointer escapes."""

    def __init__(self, area_id: str, capacity_bytes: int) -> None:
        if capacity_bytes <= 0:
            raise ValueError("AREA capacity_bytes must be strictly positive")
        self.area_id = area_id
        self.capacity_bytes = capacity_bytes
        self._cells: dict[int, AreaCell] = {}
        self._next_offset: int = 0
        self._generation: int = 0
        self._used_bytes: int = 0

    @property
    def used_bytes(self) -> int:
        return self._used_bytes

    @property
    def free_bytes(self) -> int:
        return self.capacity_bytes - self._used_bytes

    def allocate(self, size_bytes: int, initial_value: Any = None) -> BasedPointer:
        """PL/I ALLOCATE x IN(area) SET(ptr); signals ERROR(7) on exhaustion."""
        if size_bytes <= 0:
            raise ValueError("allocation size_bytes must be strictly positive")
        if self._used_bytes + size_bytes > self.capacity_bytes:
            raise Pl1ConditionSignal(
                COND_ERROR,
                7,
                f"AREA '{self.area_id}' free space exhausted ({self._used_bytes}+{size_bytes} > {self.capacity_bytes})",
            )
        self._generation += 1
        offset = self._next_offset
        self._next_offset += size_bytes
        self._used_bytes += size_bytes
        self._cells[offset] = AreaCell(
            offset=offset,
            size_bytes=size_bytes,
            generation=self._generation,
            value=initial_value,
            allocated=True,
        )
        return BasedPointer(self.area_id, offset, size_bytes, self._generation)

    def _validate(self, ptr: BasedPointer) -> AreaCell:
        if ptr.area_id != self.area_id:
            raise Pl1ConditionSignal(
                COND_ERROR,
                7,
                f"cross-AREA pointer escape rejected: {ptr.area_id} != {self.area_id}",
            )
        cell = self._cells.get(ptr.offset)
        if cell is None or not cell.allocated or cell.generation != ptr.generation:
            raise Pl1ConditionSignal(
                COND_ERROR,
                7,
                f"dangling or freed BASED pointer in AREA '{self.area_id}' at offset {ptr.offset}",
            )
        return cell

    def deref(self, ptr: BasedPointer) -> Any:
        return self._validate(ptr).value

    def store(self, ptr: BasedPointer, value: Any) -> None:
        self._validate(ptr).value = value

    def free(self, ptr: BasedPointer) -> None:
        """PL/I FREE ptr->var IN(area)."""
        cell = self._validate(ptr)
        cell.allocated = False
        cell.value = None
        self._used_bytes -= cell.size_bytes
