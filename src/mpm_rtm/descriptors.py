"""MP/M I, MP/M II, and MP/M-86 Process Descriptor (PD), UDA, and SYSDAT models.

Primary-source grounding:
  - MPM_1.0_Specification_Aug79.pdf (Sec 6.4.17 Process Descriptor)
  - MPM_II_Programmers_Guide_Aug82.pdf (Sec 3.2 Process Descriptor, Sec 3.5 SYSDAT)
  - MPM86_pgmr_Sep81.pdf (Sec 1.3.1 PD + UDA, Appendix K pdlen = 48 bytes, pf_keep = 2)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# Verified MP/M system flags & constants
FLAG_TICK_16MS = 1
FLAG_CLOCK_1S = 2
IDLE_PRIORITY = 255
DEFAULT_USER_PRIORITY = 200
MAX_FLAGS = 32

# Verified MP/M-86 PD flag bits (Appendix J/K)
PF_SYS = 0x01
PF_KEEP = 0x02   # Non-killable system/RSP process
PF_RSP = 0x04


class ProcessState(str, Enum):
    """Canonical MP/M process execution states."""

    READY = "READY"
    RUNNING = "RUNNING"
    DELAY = "DELAY"
    DQ_WAIT = "DQ_WAIT"
    NQ_WAIT = "NQ_WAIT"
    FLAG_WAIT = "FLAG_WAIT"
    POLL_WAIT = "POLL_WAIT"
    CONSOLE_WAIT = "CONSOLE_WAIT"
    TERMINATED = "TERMINATED"


def canonical_mpm_name(name: str) -> str:
    """Normalize an MP/M 8-character process or queue identifier."""
    cleaned = name.strip()[:8]
    if not cleaned:
        raise ValueError("MP/M descriptor name cannot be empty")
    return cleaned.ljust(8)


@dataclass
class ProcessDescriptor:
    """Clean-room MP/M II / MP/M-86 Process Descriptor (PD) + User Data Area (UDA).

    Priority uses MP/M convention: 0 = highest real-time priority, 255 = IDLE.
    """

    pid: int
    name: str
    priority: int = DEFAULT_USER_PRIORITY
    state: ProcessState = ProcessState.READY
    flags: int = 0
    memseg_id: int | None = None
    console_id: int = 0
    list_id: int = 0
    delay_ticks: int = 0
    waiting_flag: int | None = None
    waiting_queue: str | None = None
    taint_level: int = 0            # 0=trusted operator/system, 1=untrusted external data
    dispatch_count: int = 0
    ready_seq: int = 0              # Monotonic FIFO tie-breaker within equal priority
    owned_mx_queues: set[str] = field(default_factory=set)
    owned_record_locks: set[tuple[str, int]] = field(default_factory=set)
    uda_registers: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = canonical_mpm_name(self.name)
        if not (0 <= self.priority <= 255):
            raise ValueError(f"MP/M priority must be in 0..255, got {self.priority}")

    @property
    def is_keep(self) -> bool:
        return bool(self.flags & PF_KEEP)

    @property
    def is_rsp(self) -> bool:
        return bool(self.flags & PF_RSP)


@dataclass
class SystemDataPage:
    """MP/M II / MP/M-86 System Data Page (SYSDAT, Fn 154)."""

    tick_ms: int = 16
    ticks_per_second: int = 60
    total_ticks: int = 0
    seconds_clock: int = 0
    max_consoles: int = 4
    max_printers: int = 2
    common_base_addr: int = 0xC000
    top_memory_addr: int = 0xFFFF
    active_rsps: list[str] = field(default_factory=list)
    active_rpls: list[str] = field(default_factory=list)
