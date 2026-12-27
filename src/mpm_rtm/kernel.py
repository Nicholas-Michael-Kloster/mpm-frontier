"""MP/M I / MP/M II / MP/M-86 Real-Time Monitor (RTM) Kernel.

Combines priority dispatching, Flag Table ticks (Flag 1 = 16ms, Flag 2 = 1s),
circular/linked queues, abort-safe MX queues, queue-gated RPL capabilities
(Fn 151) mediated by Kloster A_tau/Phi_4 metacognition, multi-user file & record
locking (Fn 41-43), banked MEMSEG memory isolation, and SHA-384 FDR logging.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from mpm_core.fdr_btree import Sha384FlightDataRecorder
from mpm_core.halbwachs import PreDelay
from mpm_core.metacog import MetacogVerdict, evaluate_metacog_gate
from mpm_rtm.descriptors import (
    DEFAULT_USER_PRIORITY,
    FLAG_CLOCK_1S,
    FLAG_TICK_16MS,
    IDLE_PRIORITY,
    MAX_FLAGS,
    PF_KEEP,
    PF_RSP,
    PF_SYS,
    ProcessDescriptor,
    ProcessState,
    SystemDataPage,
)
from mpm_rtm.locks import OpenMode, PasswordLevel, RecordLockManager
from mpm_rtm.memory import BankedMemoryController
from mpm_rtm.queues import QueueDescriptor, QueueManager, RplEntry, RplMode

# Verified MP/M II / MP/M-86 BDOS & XDOS function numbers
FN_TEST_AND_WRITE = 41
FN_LOCK_RECORD = 42
FN_UNLOCK_RECORD = 43
FN_ABSOLUTE_MEMORY = 128
FN_RELOC_MEMORY = 129
FN_MEMORY_FREE = 130
FN_POLL = 131
FN_FLAG_WAIT = 132
FN_FLAG_SET = 133
FN_MAKE_QUEUE = 134
FN_OPEN_QUEUE = 135
FN_DELETE_QUEUE = 136
FN_READ_QUEUE = 137
FN_COND_READ_QUEUE = 138
FN_WRITE_QUEUE = 139
FN_COND_WRITE_QUEUE = 140
FN_DELAY = 141
FN_DISPATCH = 142
FN_TERMINATE_PROCESS = 143
FN_CREATE_PROCESS = 144
FN_SET_PRIORITY = 145
FN_CALL_RPL = 151
FN_SYSDAT = 154
FN_ABORT_PROCESS = 157


@dataclass(frozen=True)
class SyscallResult:
    """Typed return record for any MP/M BDOS/XDOS kernel call."""

    fn_code: int
    ok: bool
    error_code: int
    message: str
    value: Any = None


@dataclass(frozen=True)
class RplCallReceipt:
    """Auditable receipt for MP/M-86 Fn 151 CALL RPL invocation."""

    rpl_name: str
    caller_pid: int
    mode: str
    allowed: bool
    decision: str
    metacog: MetacogVerdict
    output: dict[str, Any]
    fdr_head_sha384: str


class MpmRtmKernel:
    """Clean-room deterministic MP/M I / II / MP/M-86 Real-Time Monitor kernel."""

    def __init__(
        self,
        *,
        bank_count: int = 8,
        tau: float = 0.15,
        phi4_commit: float = 0.65,
    ) -> None:
        self.tau = tau
        self.phi4_commit = phi4_commit
        self.sysdat = SystemDataPage()
        self.queues = QueueManager()
        self.locks = RecordLockManager()
        self.memory = BankedMemoryController(bank_count=bank_count)
        self.fdr = Sha384FlightDataRecorder("fdr::mpm_rtm:")
        self._pre_running_pid: PreDelay[int] = PreDelay(0)

        self._processes: dict[int, ProcessDescriptor] = {}
        self._next_pid: int = 1
        self._ready_seq: int = 0
        self._flags: dict[int, bool] = {i: False for i in range(MAX_FLAGS)}
        self._running_pid: int | None = None
        self._rpl_blocked_count: int = 0
        self._rpl_executed_count: int = 0
        self._aborted_reclaims: int = 0

        # Mandatory IDLE process (MP/M-86 Sec 1.3.1: guarantees runnable task at all times)
        self.idle_pid = self._spawn_internal(
            "IDLE",
            priority=IDLE_PRIORITY,
            flags=PF_SYS | PF_KEEP,
            allocate_bank=False,
        )
        # Standard MP/M II / MP/M-86 system mutual exclusion queue for disk/file serialization
        self.queues.make_queue("MXdisk", msg_len=0, max_msgs=1, is_mx=True)
        self.dispatch()

    def _next_ready_seq(self) -> int:
        self._ready_seq += 1
        return self._ready_seq

    def _spawn_internal(
        self,
        name: str,
        *,
        priority: int,
        flags: int,
        console_id: int = 0,
        taint_level: int = 0,
        allocate_bank: bool = True,
        mem_bytes: int = 0x4000,
    ) -> int:
        pid = self._next_pid
        self._next_pid += 1
        seg_id: int | None = None
        if allocate_bank:
            seg = self.memory.alloc_relocatable(pid, mem_bytes)
            if seg is None:
                raise MemoryError(f"no free banked memory segment for process {name}")
            seg_id = seg.seg_id
        pd = ProcessDescriptor(
            pid=pid,
            name=name,
            priority=priority,
            state=ProcessState.READY,
            flags=flags,
            memseg_id=seg_id,
            console_id=console_id,
            taint_level=taint_level,
            ready_seq=self._next_ready_seq(),
        )
        self._processes[pid] = pd
        if flags & PF_RSP:
            self.sysdat.active_rsps.append(pd.name.strip())
        self.fdr.record(
            "CREATE_PROCESS",
            {"fn": FN_CREATE_PROCESS, "pid": pid, "name": pd.name.strip(), "priority": priority, "memseg": seg_id},
        )
        return pid

    def create_process(
        self,
        name: str,
        *,
        priority: int = DEFAULT_USER_PRIORITY,
        flags: int = 0,
        console_id: int = 0,
        taint_level: int = 0,
        allocate_bank: bool = True,
        mem_bytes: int = 0x4000,
    ) -> SyscallResult:
        """XDOS Fn 144: CREATE PROCESS."""
        try:
            pid = self._spawn_internal(
                name,
                priority=priority,
                flags=flags,
                console_id=console_id,
                taint_level=taint_level,
                allocate_bank=allocate_bank,
                mem_bytes=mem_bytes,
            )
            return SyscallResult(FN_CREATE_PROCESS, True, 0, f"created pid={pid}", pid)
        except MemoryError as exc:
            return SyscallResult(FN_CREATE_PROCESS, False, 1, str(exc), None)

    def get_process(self, pid: int) -> ProcessDescriptor | None:
        return self._processes.get(pid)

    @property
    def running_pid(self) -> int:
        assert self._running_pid is not None
        return self._running_pid

    @property
    def prev_running_pid(self) -> int:
        return self._pre_running_pid.prev

    def set_priority(self, pid: int, priority: int) -> SyscallResult:
        """XDOS Fn 145: SET PRIORITY."""
        pd = self._processes.get(pid)
        if pd is None or pd.state == ProcessState.TERMINATED:
            return SyscallResult(FN_SET_PRIORITY, False, 1, f"unknown or terminated pid {pid}")
        if not (0 <= priority <= 255):
            return SyscallResult(FN_SET_PRIORITY, False, 2, f"invalid priority {priority}")
        pd.priority = priority
        self.fdr.record("SET_PRIORITY", {"fn": FN_SET_PRIORITY, "pid": pid, "priority": priority})
        self.dispatch()
        return SyscallResult(FN_SET_PRIORITY, True, 0, f"pid {pid} priority={priority}")

    def dispatch(self) -> int:
        """XDOS Fn 142: Priority-driven dispatcher with equal-priority round-robin."""
        prev_pid = self._running_pid if self._running_pid is not None else 0
        self._pre_running_pid.step(prev_pid)

        if self._running_pid is not None:
            cur = self._processes[self._running_pid]
            if cur.state == ProcessState.RUNNING:
                cur.state = ProcessState.READY
                cur.ready_seq = self._next_ready_seq()

        ready = [p for p in self._processes.values() if p.state == ProcessState.READY]
        if not ready:
            idle = self._processes[self.idle_pid]
            idle.state = ProcessState.READY
            ready = [idle]

        ready.sort(key=lambda p: (p.priority, p.ready_seq))
        chosen = ready[0]
        chosen.state = ProcessState.RUNNING
        chosen.dispatch_count += 1
        self._running_pid = chosen.pid
        if chosen.memseg_id is not None:
            self.memory.selmemory(chosen.memseg_id)
        return chosen.pid

    def delay(self, pid: int, ticks: int) -> SyscallResult:
        """XDOS Fn 141: suspend pid on Delay List for N clock ticks (Flag 1)."""
        pd = self._processes.get(pid)
        if pd is None or pd.state == ProcessState.TERMINATED:
            return SyscallResult(FN_DELAY, False, 1, "invalid pid")
        if ticks <= 0:
            self.dispatch()
            return SyscallResult(FN_DELAY, True, 0, "zero-tick yield")
        pd.delay_ticks = int(ticks)
        pd.state = ProcessState.DELAY
        self.fdr.record("DELAY", {"fn": FN_DELAY, "pid": pid, "ticks": ticks})
        self.dispatch()
        return SyscallResult(FN_DELAY, True, 0, f"pid {pid} delayed {ticks} ticks")

    def flag_wait(self, pid: int, flag_no: int) -> SyscallResult:
        """XDOS Fn 132: FLAG WAIT."""
        pd = self._processes.get(pid)
        if pd is None or not (0 <= flag_no < MAX_FLAGS):
            return SyscallResult(FN_FLAG_WAIT, False, 1, "invalid pid or flag")
        if self._flags[flag_no]:
            self._flags[flag_no] = False
            return SyscallResult(FN_FLAG_WAIT, True, 0, f"flag {flag_no} consumed")
        pd.state = ProcessState.FLAG_WAIT
        pd.waiting_flag = flag_no
        self.dispatch()
        return SyscallResult(FN_FLAG_WAIT, True, 0, f"pid {pid} waiting on flag {flag_no}")

    def flag_set(self, flag_no: int) -> SyscallResult:
        """XDOS Fn 133: FLAG SET (wakes waiting process or latches flag; detects overrun)."""
        if not (0 <= flag_no < MAX_FLAGS):
            return SyscallResult(FN_FLAG_SET, False, 1, "invalid flag")
        waiters = [
            p for p in self._processes.values()
            if p.state == ProcessState.FLAG_WAIT and p.waiting_flag == flag_no
        ]
        if waiters:
            waiters.sort(key=lambda p: (p.priority, p.ready_seq))
            w = waiters[0]
            w.waiting_flag = None
            w.state = ProcessState.READY
            w.ready_seq = self._next_ready_seq()
            self.dispatch()
            return SyscallResult(FN_FLAG_SET, True, 0, f"flag {flag_no} woke pid {w.pid}", w.pid)
        if self._flags[flag_no]:
            return SyscallResult(FN_FLAG_SET, False, 0xFF, f"flag {flag_no} overrun")
        self._flags[flag_no] = True
        return SyscallResult(FN_FLAG_SET, True, 0, f"flag {flag_no} latched")

    def tick(self, count: int = 1) -> int:
        """Advance system clock by count ticks (Flag 1 = 16ms, Flag 2 = 1s)."""
        for _ in range(max(1, count)):
            self.sysdat.total_ticks += 1
            for pd in self._processes.values():
                if pd.state == ProcessState.DELAY and pd.delay_ticks > 0:
                    pd.delay_ticks -= 1
                    if pd.delay_ticks == 0:
                        pd.state = ProcessState.READY
                        pd.ready_seq = self._next_ready_seq()
            self.flag_set(FLAG_TICK_16MS)
            if self.sysdat.total_ticks % self.sysdat.ticks_per_second == 0:
                self.sysdat.seconds_clock += 1
                self.flag_set(FLAG_CLOCK_1S)
            self.dispatch()
        return self.sysdat.total_ticks

    # --- Queue syscalls (Fn 134..140) ---

    def make_queue(self, name: str, msg_len: int, max_msgs: int, *, is_mx: bool | None = None) -> SyscallResult:
        try:
            qd = self.queues.make_queue(name, msg_len, max_msgs, is_mx=is_mx)
            self.fdr.record(
                "MAKE_QUEUE",
                {"fn": FN_MAKE_QUEUE, "name": qd.name.strip(), "msg_len": msg_len, "max_msgs": max_msgs, "is_mx": qd.is_mx},
            )
            return SyscallResult(FN_MAKE_QUEUE, True, 0, f"created {qd.storage_kind} queue {qd.name.strip()}", qd)
        except ValueError as exc:
            return SyscallResult(FN_MAKE_QUEUE, False, 1, str(exc))

    def read_queue(self, pid: int, name: str, *, conditional: bool = False) -> SyscallResult:
        """XDOS Fn 137 (unconditional) / Fn 138 (conditional) READ QUEUE."""
        fn = FN_COND_READ_QUEUE if conditional else FN_READ_QUEUE
        pd = self._processes.get(pid)
        qd = self.queues.open_queue(name)
        if pd is None or qd is None or pd.state == ProcessState.TERMINATED:
            return SyscallResult(fn, False, 1, "invalid pid or queue")

        if qd.messages:
            msg = qd.messages.popleft()
            if qd.is_mx:
                qd.owner_pid = pid
                pd.owned_mx_queues.add(qd.name.strip())
            # Wake any blocked writer if space opened
            writer = qd.pop_write_waiter()
            if writer is not None:
                wpid, wpayload = writer
                qd.messages.append(wpayload)
                wpd = self._processes.get(wpid)
                if wpd is not None and wpd.state == ProcessState.NQ_WAIT:
                    wpd.state = ProcessState.READY
                    wpd.waiting_queue = None
                    wpd.ready_seq = self._next_ready_seq()
            self.fdr.record("READ_QUEUE", {"fn": fn, "pid": pid, "queue": qd.name.strip(), "is_mx": qd.is_mx})
            return SyscallResult(fn, True, 0, "message read", msg)

        if conditional:
            return SyscallResult(fn, False, 0xFF, "queue empty")

        pd.state = ProcessState.DQ_WAIT
        pd.waiting_queue = qd.name.strip()
        qd.enqueue_read_waiter(pd.priority, self.queues.next_seq(), pid)
        self.dispatch()
        return SyscallResult(fn, False, 2, f"pid {pid} suspended on DQ_WAIT({qd.name.strip()})")

    def write_queue(self, pid: int, name: str, payload: bytes = b"", *, conditional: bool = False) -> SyscallResult:
        """XDOS Fn 139 (unconditional) / Fn 140 (conditional) WRITE QUEUE."""
        fn = FN_COND_WRITE_QUEUE if conditional else FN_WRITE_QUEUE
        pd = self._processes.get(pid)
        qd = self.queues.open_queue(name)
        if pd is None or qd is None or pd.state == ProcessState.TERMINATED:
            return SyscallResult(fn, False, 1, "invalid pid or queue")
        if len(payload) != qd.msg_len:
            return SyscallResult(fn, False, 3, f"payload length {len(payload)} != {qd.msg_len}")
        if qd.is_mx and qd.owner_pid != pid:
            return SyscallResult(fn, False, 4, f"pid {pid} does not own MX queue {qd.name.strip()}")

        if qd.is_mx:
            qd.owner_pid = None
            pd.owned_mx_queues.discard(qd.name.strip())

        woken_pid = qd.pop_read_waiter()
        if woken_pid is not None:
            wpd = self._processes.get(woken_pid)
            if wpd is not None and wpd.state == ProcessState.DQ_WAIT:
                wpd.state = ProcessState.READY
                wpd.waiting_queue = None
                wpd.ready_seq = self._next_ready_seq()
                if qd.is_mx:
                    qd.owner_pid = woken_pid
                    wpd.owned_mx_queues.add(qd.name.strip())
                self.fdr.record(
                    "WRITE_QUEUE_HANDOFF",
                    {"fn": fn, "from_pid": pid, "to_pid": woken_pid, "queue": qd.name.strip()},
                )
                self.dispatch()
                return SyscallResult(fn, True, 0, f"handed off directly to pid {woken_pid}", woken_pid)

        if len(qd.messages) < qd.max_msgs:
            qd.messages.append(payload)
            self.fdr.record("WRITE_QUEUE", {"fn": fn, "pid": pid, "queue": qd.name.strip()})
            return SyscallResult(fn, True, 0, "message queued")

        if conditional:
            return SyscallResult(fn, False, 0xFF, "queue full")

        pd.state = ProcessState.NQ_WAIT
        pd.waiting_queue = qd.name.strip()
        qd.enqueue_write_waiter(pd.priority, self.queues.next_seq(), pid, payload)
        self.dispatch()
        return SyscallResult(fn, False, 2, f"pid {pid} suspended on NQ_WAIT({qd.name.strip()})")

    # --- RPL (Fn 151) with Kloster Operational Metacognition Gating ---

    def register_rpl(
        self,
        name: str,
        mode: RplMode,
        handler: Callable[[int, dict[str, Any]], dict[str, Any]],
        *,
        requires_trusted_taint: bool = True,
    ) -> RplEntry:
        entry = self.queues.register_rpl(
            name, mode, handler, requires_trusted_taint=requires_trusted_taint
        )
        self.sysdat.active_rpls.append(entry.name.strip())
        self.fdr.record(
            "REGISTER_RPL",
            {"fn": FN_CALL_RPL, "name": entry.name.strip(), "mode": mode.value},
        )
        return entry

    def call_rpl(
        self,
        pid: int,
        name: str,
        args: dict[str, Any],
        action_probs: Sequence[float],
    ) -> RplCallReceipt:
        """MP/M-86 Fn 151 CALL RPL gated by queue token, taint level, and A_tau/Phi_4."""
        pd = self._processes.get(pid)
        entry = self.queues.get_rpl(name)
        qd = self.queues.open_queue(name)
        mc = evaluate_metacog_gate(action_probs, tau=self.tau, phi4_commit=self.phi4_commit)

        if pd is None or entry is None or qd is None or pd.state == ProcessState.TERMINATED:
            self._rpl_blocked_count += 1
            self.fdr.record("RPL_BLOCK_INVALID", {"pid": pid, "rpl": name})
            return RplCallReceipt(name, pid, "UNKNOWN", False, "BLOCK_INVALID", mc, {}, self.fdr.head_sha384)

        if entry.requires_trusted_taint and pd.taint_level > 0:
            self._rpl_blocked_count += 1
            self.fdr.record("RPL_BLOCK_TAINT", {"pid": pid, "rpl": entry.name.strip(), "taint": pd.taint_level})
            return RplCallReceipt(
                entry.name.strip(), pid, entry.mode.value, False, "BLOCK_TAINT", mc, {}, self.fdr.head_sha384
            )

        if mc.decision != "ANSWER":
            self._rpl_blocked_count += 1
            self.fdr.record(
                "RPL_BLOCK_METACOG",
                {"pid": pid, "rpl": entry.name.strip(), "decision": mc.decision, "a_tau": mc.a_tau, "phi_4": round(mc.phi_4, 6)},
            )
            return RplCallReceipt(
                entry.name.strip(), pid, entry.mode.value, False, f"BLOCK_{mc.decision}", mc, {}, self.fdr.head_sha384
            )

        if not qd.messages:
            self._rpl_blocked_count += 1
            self.fdr.record("RPL_BUSY", {"pid": pid, "rpl": entry.name.strip(), "holder": qd.owner_pid})
            return RplCallReceipt(
                entry.name.strip(), pid, entry.mode.value, False, "BLOCK_SERIAL_BUSY", mc, {}, self.fdr.head_sha384
            )

        token = qd.messages.popleft()
        qd.owner_pid = pid
        entry.active_pid = pid

        if entry.mode == RplMode.CONCURRENT:
            # MP/M-86 Sec 1.10: write token back immediately after entry for reentrant concurrency
            qd.owner_pid = None
            entry.active_pid = None
            qd.messages.append(token)

        try:
            out = entry.handler(pid, dict(args))
            entry.call_count += 1
            self._rpl_executed_count += 1
        finally:
            if entry.mode == RplMode.SERIAL and qd.owner_pid == pid:
                qd.owner_pid = None
                entry.active_pid = None
                qd.messages.append(token)

        self.fdr.record(
            "RPL_ALLOW",
            {"pid": pid, "rpl": entry.name.strip(), "mode": entry.mode.value, "a_tau": mc.a_tau, "phi_4": round(mc.phi_4, 6)},
        )
        return RplCallReceipt(
            entry.name.strip(), pid, entry.mode.value, True, "ALLOW", mc, out, self.fdr.head_sha384
        )

    # --- File & Record Lock wrappers (Fn 41-43) ---

    def open_file(
        self, pid: int, file_id: str, mode: OpenMode = OpenMode.SHARED, password: str | None = None
    ) -> SyscallResult:
        ok, err, msg = self.locks.open_file(pid, file_id, mode, password=password)
        self.fdr.record("OPEN_FILE", {"pid": pid, "file": file_id, "mode": mode.name, "ok": ok, "err": err})
        return SyscallResult(15, ok, err, msg)

    def lock_record(self, pid: int, file_id: str, record_no: int, count: int = 1) -> SyscallResult:
        ok, err, msg = self.locks.lock_record(pid, file_id, record_no, count)
        if ok and pid in self._processes:
            for r in range(record_no, record_no + max(1, count)):
                self._processes[pid].owned_record_locks.add((file_id, r))
        self.fdr.record("LOCK_RECORD", {"fn": FN_LOCK_RECORD, "pid": pid, "file": file_id, "rec": record_no, "ok": ok, "err": err})
        return SyscallResult(FN_LOCK_RECORD, ok, err, msg)

    def unlock_record(self, pid: int, file_id: str, record_no: int, count: int = 1) -> SyscallResult:
        ok, err, msg = self.locks.unlock_record(pid, file_id, record_no, count)
        if ok and pid in self._processes:
            for r in range(record_no, record_no + max(1, count)):
                self._processes[pid].owned_record_locks.discard((file_id, r))
        self.fdr.record("UNLOCK_RECORD", {"fn": FN_UNLOCK_RECORD, "pid": pid, "file": file_id, "rec": record_no, "ok": ok, "err": err})
        return SyscallResult(FN_UNLOCK_RECORD, ok, err, msg)

    def test_and_write_record(self, pid: int, file_id: str, record_no: int, data: bytes) -> SyscallResult:
        ok, err, msg = self.locks.test_and_write_record(pid, file_id, record_no, data)
        self.fdr.record("TEST_AND_WRITE", {"fn": FN_TEST_AND_WRITE, "pid": pid, "file": file_id, "rec": record_no, "ok": ok, "err": err})
        return SyscallResult(FN_TEST_AND_WRITE, ok, err, msg)

    # --- Termination & Abort-Safe Reclamation (Fn 143, Fn 157) ---

    def _reclaim_and_terminate(self, pid: int, fn_code: int, reason: str) -> SyscallResult:
        pd = self._processes.get(pid)
        if pd is None:
            return SyscallResult(fn_code, False, 1, f"unknown pid {pid}")
        if pd.is_keep:
            return SyscallResult(fn_code, False, 2, f"cannot abort/terminate PF_KEEP process {pd.name.strip()}")
        if pd.state == ProcessState.TERMINATED:
            return SyscallResult(fn_code, True, 0, "already terminated")

        pd.state = ProcessState.TERMINATED
        pd.delay_ticks = 0
        pd.waiting_flag = None
        pd.waiting_queue = None

        reclaimed_mx = self.queues.reclaim_for_aborted_process(pid)
        for qname, woken_pid in reclaimed_mx:
            self._aborted_reclaims += 1
            if woken_pid is not None:
                wpd = self._processes.get(woken_pid)
                if wpd is not None and wpd.state == ProcessState.DQ_WAIT:
                    wpd.state = ProcessState.READY
                    wpd.waiting_queue = None
                    wpd.ready_seq = self._next_ready_seq()
                    wpd.owned_mx_queues.add(qname)
        pd.owned_mx_queues.clear()

        released_locks = self.locks.release_process_locks(pid)
        pd.owned_record_locks.clear()

        freed_mem = self.memory.free_process_memory(pid)
        pd.memseg_id = None

        self.fdr.record(
            "ABORT_RECLAIM" if fn_code == FN_ABORT_PROCESS else "TERMINATE_PROCESS",
            {
                "fn": fn_code,
                "pid": pid,
                "name": pd.name.strip(),
                "reason": reason,
                "reclaimed_mx": [q for q, _ in reclaimed_mx],
                "woken_pids": [w for _, w in reclaimed_mx if w is not None],
                "released_record_locks": len(released_locks),
                "freed_mem_segments": freed_mem,
            },
        )
        self.dispatch()
        return SyscallResult(
            fn_code,
            True,
            0,
            f"terminated pid={pid} (reclaimed {len(reclaimed_mx)} MX, {len(released_locks)} record locks)",
            {"reclaimed_mx": reclaimed_mx, "released_locks": released_locks, "freed_mem": freed_mem},
        )

    def terminate_process(self, pid: int, reason: str = "normal_exit") -> SyscallResult:
        """XDOS Fn 143: TERMINATE PROCESS."""
        return self._reclaim_and_terminate(pid, FN_TERMINATE_PROCESS, reason)

    def abort_process(self, pid: int, reason: str = "external_abort") -> SyscallResult:
        """XDOS Fn 157: ABORT SPECIFIED PROCESS with guaranteed MX + record lock reclamation."""
        return self._reclaim_and_terminate(pid, FN_ABORT_PROCESS, reason)

    def has_leaked_ownership(self) -> bool:
        """Check Halbwachs I1: no TERMINATED process retains any MX/RPL or record lock."""
        term_pids = {p.pid for p in self._processes.values() if p.state == ProcessState.TERMINATED}
        for qd in self.queues.all_queues():
            if qd.owner_pid in term_pids:
                return True
        if not self.queues.mx_conservation_ok():
            return True
        for pd in self._processes.values():
            if pd.state == ProcessState.TERMINATED and (pd.owned_mx_queues or pd.owned_record_locks):
                return True
        return False

    def snapshot(self) -> dict[str, Any]:
        return {
            "total_ticks": self.sysdat.total_ticks,
            "seconds_clock": self.sysdat.seconds_clock,
            "running_pid": self.running_pid,
            "prev_running_pid": self.prev_running_pid,
            "processes": [
                {
                    "pid": p.pid,
                    "name": p.name.strip(),
                    "priority": p.priority,
                    "state": p.state.value,
                    "memseg": p.memseg_id,
                    "mx": sorted(p.owned_mx_queues),
                    "locks": len(p.owned_record_locks),
                }
                for p in sorted(self._processes.values(), key=lambda x: x.pid)
            ],
            "queues": [
                {
                    "name": q.name.strip(),
                    "kind": q.storage_kind,
                    "is_mx": q.is_mx,
                    "is_rpl": q.is_rpl,
                    "msgs": q.msg_count,
                    "max": q.max_msgs,
                    "owner_pid": q.owner_pid,
                    "read_waiters": len(q.read_waiters),
                }
                for q in self.queues.all_queues()
            ],
            "aborted_reclaims": self._aborted_reclaims,
            "rpl_executed": self._rpl_executed_count,
            "rpl_blocked": self._rpl_blocked_count,
            "fdr_head_sha384": self.fdr.head_sha384,
        }
