"""Pascal/MT+ 15-Area / 255-Overlay Bounded Fixed-RAM Manager.

Primary-source grounding:
  - Pascal_MT+_Language_CPM_Programmers_Guide_Mar83.pdf (Sec 3.2.1 Overlay System:
    up to 255 overlays, up to 15 independent overlay areas, overlay-to-overlay calls
    including same-area swaps, root visibility)
  - PL1_Language_Reference_Manual_Oct82.pdf (Table 9-1 ERROR(10) overlay size
    collision, ERROR(11) overlay nesting depth exceeded)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

MAX_OVERLAYS = 255
MAX_OVERLAY_AREAS = 15
ERR_OVERLAY_NO_FILE = 8
ERR_OVERLAY_SIZE = 10
ERR_OVERLAY_NESTING = 11


class OverlayFault(RuntimeError):
    """Deterministic overlay admission or runtime nesting fault."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"ERROR({code}): {message}")
        self.code = code
        self.detail = message


@dataclass
class OverlayArea:
    """Single fixed-capacity overlay slot in RAM."""

    area_id: int
    slot_bytes: int
    active_overlay: str | None = None
    swap_count: int = 0


@dataclass(frozen=True)
class OverlaySpec:
    """Registered relocatable overlay unit mapped to a specific overlay area."""

    overlay_id: int
    name: str
    area_id: int
    size_bytes: int
    entry_fn: Callable[[dict[str, Any]], dict[str, Any]]
    modules: tuple[str, ...] = ()


class OverlayManager:
    """Enforces deterministic fixed-RAM overlay execution across up to 15 areas / 255 overlays."""

    def __init__(
        self,
        *,
        ram_ceiling_bytes: int = 49152,   # 48 KB classic CP/M-Pascal/MT+ minimum floor
        root_bytes: int = 16384,
        max_nesting_depth: int = 8,
    ) -> None:
        if root_bytes <= 0 or root_bytes > ram_ceiling_bytes:
            raise ValueError("root_bytes must lie in (0, ram_ceiling_bytes]")
        self.ram_ceiling_bytes = ram_ceiling_bytes
        self.root_bytes = root_bytes
        self.max_nesting_depth = max_nesting_depth
        self.areas: dict[int, OverlayArea] = {}
        self.overlays: dict[str, OverlaySpec] = {}
        self._call_stack: list[tuple[int, str]] = []   # (area_id, overlay_name)
        self.peak_resident_bytes: int = root_bytes
        self.total_swaps: int = 0
        self.root_state: dict[str, Any] = {}

    def define_area(self, area_id: int, slot_bytes: int) -> OverlayArea:
        if not (1 <= area_id <= MAX_OVERLAY_AREAS):
            raise ValueError(f"area_id must be in 1..{MAX_OVERLAY_AREAS}, got {area_id}")
        if area_id in self.areas:
            raise ValueError(f"overlay area {area_id} already defined")
        if slot_bytes <= 0:
            raise ValueError("slot_bytes must be strictly positive")
        projected = self.reserved_ram_bytes + slot_bytes
        if projected > self.ram_ceiling_bytes:
            raise OverlayFault(
                ERR_OVERLAY_SIZE,
                f"area {area_id} ({slot_bytes}B) exceeds RAM ceiling ({projected}B > {self.ram_ceiling_bytes}B)",
            )
        area = OverlayArea(area_id=area_id, slot_bytes=slot_bytes)
        self.areas[area_id] = area
        return area

    @property
    def reserved_ram_bytes(self) -> int:
        return self.root_bytes + sum(a.slot_bytes for a in self.areas.values())

    @property
    def active_resident_bytes(self) -> int:
        total = self.root_bytes
        for area in self.areas.values():
            if area.active_overlay is not None:
                total += self.overlays[area.active_overlay].size_bytes
        return total

    def register_overlay(
        self,
        name: str,
        area_id: int,
        size_bytes: int,
        entry_fn: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        modules: tuple[str, ...] = (),
    ) -> OverlaySpec:
        if len(self.overlays) >= MAX_OVERLAYS:
            raise OverlayFault(ERR_OVERLAY_SIZE, f"maximum {MAX_OVERLAYS} overlays exceeded")
        if area_id not in self.areas:
            raise OverlayFault(ERR_OVERLAY_NO_FILE, f"overlay area {area_id} not defined")
        area = self.areas[area_id]
        if size_bytes <= 0 or size_bytes > area.slot_bytes:
            raise OverlayFault(
                ERR_OVERLAY_SIZE,
                f"overlay '{name}' ({size_bytes}B) overflows area {area_id} slot ({area.slot_bytes}B)",
            )
        if name in self.overlays:
            raise ValueError(f"duplicate overlay name: {name}")
        spec = OverlaySpec(
            overlay_id=len(self.overlays) + 1,
            name=name,
            area_id=area_id,
            size_bytes=size_bytes,
            entry_fn=entry_fn,
            modules=modules,
        )
        self.overlays[name] = spec
        return spec

    def call_overlay(self, name: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Swap overlay into its assigned area if needed, execute, and restore prior area resident."""
        spec = self.overlays.get(name)
        if spec is None:
            raise OverlayFault(ERR_OVERLAY_NO_FILE, f"unknown overlay '{name}'")
        if len(self._call_stack) >= self.max_nesting_depth:
            raise OverlayFault(
                ERR_OVERLAY_NESTING,
                f"nesting depth {len(self._call_stack) + 1} exceeds max {self.max_nesting_depth}",
            )

        area = self.areas[spec.area_id]
        prev_resident = area.active_overlay
        if prev_resident != spec.name:
            area.active_overlay = spec.name
            area.swap_count += 1
            self.total_swaps += 1

        resident_now = self.active_resident_bytes
        if resident_now > self.peak_resident_bytes:
            self.peak_resident_bytes = resident_now
        if resident_now > self.ram_ceiling_bytes:
            raise OverlayFault(
                ERR_OVERLAY_SIZE,
                f"resident footprint {resident_now}B exceeds ceiling {self.ram_ceiling_bytes}B",
            )

        self._call_stack.append((spec.area_id, spec.name))
        try:
            ctx = dict(payload or {})
            ctx["_root"] = self.root_state
            ctx["_manager"] = self
            return spec.entry_fn(ctx)
        finally:
            self._call_stack.pop()
            # If caller in the same overlay area was displaced, swap caller back cleanly on return
            if prev_resident is not None and area.active_overlay != prev_resident:
                area.active_overlay = prev_resident
                area.swap_count += 1
                self.total_swaps += 1

    def verify_bounds(self) -> bool:
        """Verify Halbwachs I4: reserved & peak active RAM stay strictly <= ram_ceiling_bytes."""
        if len(self.areas) > MAX_OVERLAY_AREAS or len(self.overlays) > MAX_OVERLAYS:
            return False
        if self.reserved_ram_bytes > self.ram_ceiling_bytes:
            return False
        if self.peak_resident_bytes > self.ram_ceiling_bytes:
            return False
        for ov in self.overlays.values():
            area = self.areas.get(ov.area_id)
            if area is None or ov.size_bytes > area.slot_bytes:
                return False
        return True

    def snapshot(self) -> dict[str, Any]:
        return {
            "ram_ceiling_bytes": self.ram_ceiling_bytes,
            "root_bytes": self.root_bytes,
            "reserved_ram_bytes": self.reserved_ram_bytes,
            "active_resident_bytes": self.active_resident_bytes,
            "peak_resident_bytes": self.peak_resident_bytes,
            "total_library_bytes": sum(o.size_bytes for o in self.overlays.values()),
            "overlay_count": len(self.overlays),
            "area_count": len(self.areas),
            "total_swaps": self.total_swaps,
            "areas": [
                {
                    "area_id": a.area_id,
                    "slot_bytes": a.slot_bytes,
                    "active_overlay": a.active_overlay,
                    "swap_count": a.swap_count,
                }
                for a in sorted(self.areas.values(), key=lambda x: x.area_id)
            ],
        }
