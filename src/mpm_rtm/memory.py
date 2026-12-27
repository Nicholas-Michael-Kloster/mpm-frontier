"""MP/M II Banked Memory Segments (MEMSEG / SELMEMORY) & MP/M-86 MCB Allocator.

Primary-source grounding:
  - MPM_II_System_Implementors_Guide_Aug82.pdf (Sec 5.2.21 Memory Segment Table,
    XIOS SELMEMORY, Common Memory Base Page)
  - MPM86_pgmr_Sep81.pdf (Sec 1.4 Memory Module MEM, Fn 128/129/130)
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MemorySegment:
    """MP/M II Banked Memory Segment Table entry (MEMSEG)."""

    seg_id: int
    bank: int
    base_addr: int
    size_bytes: int
    owner_pid: int | None = None

    @property
    def end_addr(self) -> int:
        return self.base_addr + self.size_bytes


@dataclass
class MemoryControlBlock:
    """MP/M-86 segmented Memory Control Block (MCB, paragraph-aligned)."""

    mcb_id: int
    base_addr: int
    size_bytes: int
    owner_pid: int


class BankedMemoryController:
    """Enforces disjoint bank-switched segments + immutable Common Memory boundary."""

    def __init__(
        self,
        *,
        common_base_addr: int = 0xC000,
        top_addr: int = 0x10000,
        bank_count: int = 4,
        bank_seg_size: int = 0xC000,
    ) -> None:
        if common_base_addr <= 0 or common_base_addr >= top_addr:
            raise ValueError("common_base_addr must lie strictly within (0, top_addr)")
        self.common_base_addr = common_base_addr
        self.top_addr = top_addr
        self.active_bank: int = 0
        self.segments: dict[int, MemorySegment] = {}
        for bank in range(bank_count):
            seg_size = min(bank_seg_size, common_base_addr)
            self.segments[bank] = MemorySegment(
                seg_id=bank,
                bank=bank,
                base_addr=0x0000,
                size_bytes=seg_size,
                owner_pid=None,
            )
        self._mcbs: dict[int, MemoryControlBlock] = {}
        self._next_mcb_id: int = 1

    def selmemory(self, bank: int) -> int:
        """XIOS SELMEMORY: switch active hardware memory bank."""
        if bank not in self.segments:
            raise ValueError(f"unknown memory bank: {bank}")
        self.active_bank = bank
        return self.active_bank

    def alloc_relocatable(self, pid: int, requested_bytes: int) -> MemorySegment | None:
        """XDOS Fn 129: allocate a free bank-switched memory segment for pid."""
        if requested_bytes <= 0 or requested_bytes > self.common_base_addr:
            return None
        for seg in self.segments.values():
            if seg.owner_pid is None and seg.size_bytes >= requested_bytes:
                seg.owner_pid = pid
                return seg
        return None

    def alloc_absolute(self, pid: int, base_addr: int, size_bytes: int) -> MemoryControlBlock | None:
        """XDOS Fn 128: allocate a non-overlapping absolute region below common memory."""
        if size_bytes <= 0 or base_addr < 0 or (base_addr + size_bytes) > self.common_base_addr:
            return None
        end = base_addr + size_bytes
        for mcb in self._mcbs.values():
            if not (end <= mcb.base_addr or base_addr >= (mcb.base_addr + mcb.size_bytes)):
                return None
        mcb = MemoryControlBlock(
            mcb_id=self._next_mcb_id,
            base_addr=base_addr,
            size_bytes=size_bytes,
            owner_pid=pid,
        )
        self._next_mcb_id += 1
        self._mcbs[mcb.mcb_id] = mcb
        return mcb

    def free_process_memory(self, pid: int) -> int:
        """XDOS Fn 130: release all banked segments and MCBs owned by pid."""
        freed = 0
        for seg in self.segments.values():
            if seg.owner_pid == pid:
                seg.owner_pid = None
                freed += 1
        drop_mcbs = [mid for mid, mcb in self._mcbs.items() if mcb.owner_pid == pid]
        for mid in drop_mcbs:
            del self._mcbs[mid]
            freed += 1
        return freed

    def verify_isolation(self) -> bool:
        """Verify zero overlap across MCBs and zero intrusion into Common Memory."""
        for seg in self.segments.values():
            if seg.end_addr > self.common_base_addr:
                return False
        ordered = sorted(self._mcbs.values(), key=lambda m: m.base_addr)
        for idx, mcb in enumerate(ordered):
            if mcb.base_addr + mcb.size_bytes > self.common_base_addr:
                return False
            if idx + 1 < len(ordered):
                if mcb.base_addr + mcb.size_bytes > ordered[idx + 1].base_addr:
                    return False
        return True
