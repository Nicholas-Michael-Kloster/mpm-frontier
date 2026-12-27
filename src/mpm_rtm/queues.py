"""MP/M II / MP/M-86 Queue Manager, Abort-Safe MX Queues, and Queue-Gated RPLs.

Primary-source grounding:
  - MPM_II_Programmers_Guide_Aug82.pdf (Sec 1.2.2 Mutual Exclusion Queues,
    Fn 134..140 Queue calls, circular 0..2B vs linked >=3B queues)
  - MPM86_pgmr_Sep81.pdf (Sec 1.3.2 MX owner PD tracking & abort auto-release,
    Sec 1.10 Resident Procedure Library Fn 151 serial vs concurrent queue tokens)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from mpm_rtm.descriptors import canonical_mpm_name


class RplMode(str, Enum):
    """MP/M-86 Section 1.10 Resident Procedure Library concurrency modes."""

    SERIAL = "SERIAL"          # Queue token held across procedure call until return
    CONCURRENT = "CONCURRENT"  # Queue token written back immediately after entry


@dataclass
class QueueDescriptor:
    """MP/M Queue Control Block (QCB) + Queue Buffer."""

    name: str
    msg_len: int
    max_msgs: int
    is_mx: bool = False
    is_rpl: bool = False
    owner_pid: int | None = None
    messages: deque[bytes] = field(default_factory=deque)
    read_waiters: list[tuple[int, int, int]] = field(default_factory=list)   # (priority, seq, pid)
    write_waiters: list[tuple[int, int, int, bytes]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = canonical_mpm_name(self.name)
        if self.msg_len < 0:
            raise ValueError("msg_len must be >= 0")
        if self.max_msgs < 1:
            raise ValueError("max_msgs must be >= 1")
        if self.name.startswith("MX") and self.msg_len == 0:
            self.is_mx = True

    @property
    def storage_kind(self) -> str:
        """MP/M II Fn 134 rule: 0..2 byte messages use circular queues; >=3 use linked."""
        return "CIRCULAR" if self.msg_len <= 2 else "LINKED"

    @property
    def msg_count(self) -> int:
        return len(self.messages)

    def enqueue_read_waiter(self, priority: int, seq: int, pid: int) -> None:
        self.read_waiters.append((priority, seq, pid))
        self.read_waiters.sort(key=lambda item: (item[0], item[1]))

    def pop_read_waiter(self) -> int | None:
        if not self.read_waiters:
            return None
        return self.read_waiters.pop(0)[2]

    def remove_waiter(self, pid: int) -> None:
        self.read_waiters = [w for w in self.read_waiters if w[2] != pid]
        self.write_waiters = [w for w in self.write_waiters if w[2] != pid]

    def enqueue_write_waiter(self, priority: int, seq: int, pid: int, payload: bytes) -> None:
        self.write_waiters.append((priority, seq, pid, payload))
        self.write_waiters.sort(key=lambda item: (item[0], item[1]))

    def pop_write_waiter(self) -> tuple[int, bytes] | None:
        if not self.write_waiters:
            return None
        _, _, pid, payload = self.write_waiters.pop(0)
        return pid, payload


@dataclass
class RplEntry:
    """Registered Resident Procedure Library entry backed by a single-token queue."""

    name: str
    mode: RplMode
    handler: Callable[[int, dict[str, Any]], dict[str, Any]]
    requires_trusted_taint: bool = True
    call_count: int = 0
    active_pid: int | None = None


class QueueManager:
    """Manages named MP/M queues, abort-safe MX semaphores, and RPL registries."""

    def __init__(self) -> None:
        self._queues: dict[str, QueueDescriptor] = {}
        self._rpls: dict[str, RplEntry] = {}
        self._wait_seq: int = 0

    def next_seq(self) -> int:
        self._wait_seq += 1
        return self._wait_seq

    def make_queue(
        self,
        name: str,
        msg_len: int,
        max_msgs: int,
        *,
        is_mx: bool | None = None,
        is_rpl: bool = False,
        initial_mx_available: bool = True,
    ) -> QueueDescriptor:
        key = canonical_mpm_name(name)
        if key in self._queues:
            raise ValueError(f"Queue already exists: {key.strip()}")
        mx_flag = (key.startswith("MX") and msg_len == 0) if is_mx is None else bool(is_mx)
        if mx_flag and (msg_len != 0 or max_msgs != 1):
            raise ValueError("MX queue requires msg_len=0 and max_msgs=1")
        qd = QueueDescriptor(
            name=key,
            msg_len=msg_len,
            max_msgs=max_msgs,
            is_mx=mx_flag,
            is_rpl=is_rpl,
        )
        if mx_flag and initial_mx_available:
            qd.messages.append(b"")
        self._queues[key] = qd
        return qd

    def open_queue(self, name: str) -> QueueDescriptor | None:
        return self._queues.get(canonical_mpm_name(name))

    def delete_queue(self, name: str) -> bool:
        key = canonical_mpm_name(name)
        qd = self._queues.get(key)
        if qd is None:
            return False
        if qd.read_waiters or qd.write_waiters or qd.owner_pid is not None:
            return False
        del self._queues[key]
        self._rpls.pop(key, None)
        return True

    def register_rpl(
        self,
        name: str,
        mode: RplMode,
        handler: Callable[[int, dict[str, Any]], dict[str, Any]],
        requires_trusted_taint: bool = True,
    ) -> RplEntry:
        """Create an MP/M-86 Section 1.10 single-token 4-byte RPL queue."""
        key = canonical_mpm_name(name)
        qd = self.make_queue(key, msg_len=4, max_msgs=1, is_mx=False, is_rpl=True)
        # 4-byte double-word handle token (clean-room integer pointer surrogate)
        qd.messages.append(len(self._rpls).to_bytes(4, "little"))
        entry = RplEntry(
            name=key,
            mode=mode,
            handler=handler,
            requires_trusted_taint=requires_trusted_taint,
        )
        self._rpls[key] = entry
        return entry

    def get_rpl(self, name: str) -> RplEntry | None:
        return self._rpls.get(canonical_mpm_name(name))

    def all_queues(self) -> list[QueueDescriptor]:
        return list(self._queues.values())

    def all_rpls(self) -> list[RplEntry]:
        return list(self._rpls.values())

    def mx_conservation_ok(self) -> bool:
        """Verify invariant: for every MX queue, msg_count + (owner_pid is not None) == 1."""
        for qd in self._queues.values():
            if qd.is_mx:
                owners = 1 if qd.owner_pid is not None else 0
                if qd.msg_count + owners != 1:
                    return False
        return True

    def reclaim_for_aborted_process(self, pid: int) -> list[tuple[str, int | None]]:
        """Automatically release MX & serial-RPL tokens owned by an aborted/terminated PD.

        Returns a list of (queue_name, woken_pid_or_none) transitions performed.
        """
        reclaimed: list[tuple[str, int | None]] = []
        for qd in self._queues.values():
            qd.remove_waiter(pid)
            if qd.owner_pid == pid:
                qd.owner_pid = None
                if qd.is_rpl and qd.name in self._rpls:
                    self._rpls[qd.name].active_pid = None
                token = b"" if qd.is_mx else (0).to_bytes(qd.msg_len, "little")
                woken = qd.pop_read_waiter()
                if woken is not None:
                    qd.owner_pid = woken
                    if qd.is_rpl and qd.name in self._rpls:
                        self._rpls[qd.name].active_pid = woken
                    reclaimed.append((qd.name.strip(), woken))
                else:
                    if len(qd.messages) < qd.max_msgs:
                        qd.messages.append(token)
                    reclaimed.append((qd.name.strip(), None))
        return reclaimed
