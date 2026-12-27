"""MP/M II / MP/M-86 Multi-User File and Record Locking (BDOS Fn 41-43, 106).

Primary-source grounding:
  - MPM_II_Programmers_Guide_Aug82.pdf (Open modes Locked/Unlocked/Read-Only,
    Fn 41 Test and Write Record, Fn 42 Lock Record, Fn 43 Unlock Record,
    Fn 106 Set Default Password)
  - PL1_Language_Reference_Manual_Oct82.pdf (Sec 10.1 ENVIRONMENT(Locked|Readonly|Shared),
    Table 9-1 ERROR(15) File Not Open on LOCK/UNLOCK)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

ERR_OK = 0
ERR_FILE_LOCKED = 5
ERR_RECORD_LOCKED = 8
ERR_RECORD_NOT_LOCKED = 9
ERR_PASSWORD_DENIED = 7
ERR_FILE_NOT_OPEN = 15   # Matches PL/I Table 9-1 ERROR(15)


class OpenMode(IntEnum):
    """MP/M II F_OPEN file sharing modes."""

    LOCKED = 0     # Exclusive access; prevents all other openers
    SHARED = 1     # Unlocked/shared mode; allows per-record Fn 42/43 locks
    READONLY = 2   # Multi-user read-only; blocks writes and deletion


class PasswordLevel(IntEnum):
    """MP/M II XFCB password protection levels."""

    NONE = 0
    DELETE = 1
    WRITE = 2
    READ = 3


@dataclass
class FileEntry:
    """In-memory multi-user file descriptor with MP/M II record lock table."""

    file_id: str
    password: str = ""
    password_level: PasswordLevel = PasswordLevel.NONE
    open_handles: dict[int, OpenMode] = field(default_factory=dict)    # pid -> OpenMode
    record_locks: dict[int, int] = field(default_factory=dict)         # rec_no -> owner_pid
    records: dict[int, bytes] = field(default_factory=dict)            # rec_no -> 128B sector


class RecordLockManager:
    """Enforces MP/M II file-open and record-lock mutual exclusion invariants."""

    def __init__(self) -> None:
        self._files: dict[str, FileEntry] = {}
        self._default_passwords: dict[int, str] = {}

    def set_default_password(self, pid: int, password: str) -> None:
        """BDOS Fn 106: SET DEFAULT PASSWORD."""
        self._default_passwords[pid] = password

    def register_file(
        self,
        file_id: str,
        *,
        password: str = "",
        password_level: PasswordLevel = PasswordLevel.NONE,
    ) -> FileEntry:
        entry = self._files.get(file_id)
        if entry is None:
            entry = FileEntry(file_id=file_id, password=password, password_level=password_level)
            self._files[file_id] = entry
        else:
            entry.password = password
            entry.password_level = password_level
        return entry

    def _password_ok(self, entry: FileEntry, pid: int, required_level: PasswordLevel, supplied: str | None) -> bool:
        if entry.password_level < required_level or not entry.password:
            return True
        candidate = supplied if supplied is not None else self._default_passwords.get(pid, "")
        return candidate == entry.password

    def open_file(
        self,
        pid: int,
        file_id: str,
        mode: OpenMode = OpenMode.LOCKED,
        password: str | None = None,
    ) -> tuple[bool, int, str]:
        """Open file under MP/M II Locked/Shared/Readonly rules."""
        entry = self._files.get(file_id)
        if entry is None:
            entry = self.register_file(file_id)

        req_lvl = PasswordLevel.READ if mode == OpenMode.READONLY else PasswordLevel.WRITE
        if not self._password_ok(entry, pid, req_lvl, password):
            return False, ERR_PASSWORD_DENIED, f"password required for {file_id}"

        other_modes = {p: m for p, m in entry.open_handles.items() if p != pid}
        if mode == OpenMode.LOCKED and other_modes:
            return False, ERR_FILE_LOCKED, f"{file_id} already open by pid(s) {sorted(other_modes)}"
        if any(m == OpenMode.LOCKED for m in other_modes.values()):
            return False, ERR_FILE_LOCKED, f"{file_id} exclusively locked by another process"
        if mode == OpenMode.SHARED and any(m == OpenMode.READONLY for m in other_modes.values()):
            return False, ERR_FILE_LOCKED, f"{file_id} open in READONLY mode by another process"
        if mode == OpenMode.READONLY and any(m == OpenMode.SHARED for m in other_modes.values()):
            return False, ERR_FILE_LOCKED, f"{file_id} open in SHARED write mode by another process"

        entry.open_handles[pid] = mode
        return True, ERR_OK, f"opened {file_id} in {mode.name} mode"

    def close_file(self, pid: int, file_id: str) -> tuple[bool, int, str]:
        entry = self._files.get(file_id)
        if entry is None or pid not in entry.open_handles:
            return False, ERR_FILE_NOT_OPEN, f"{file_id} not open for pid {pid}"
        del entry.open_handles[pid]
        to_drop = [rec for rec, owner in entry.record_locks.items() if owner == pid]
        for rec in to_drop:
            del entry.record_locks[rec]
        return True, ERR_OK, f"closed {file_id} and released {len(to_drop)} locks"

    def lock_record(self, pid: int, file_id: str, record_no: int, count: int = 1) -> tuple[bool, int, str]:
        """BDOS Fn 42: LOCK RECORD (1 or more consecutive records in SHARED mode)."""
        entry = self._files.get(file_id)
        if entry is None or pid not in entry.open_handles:
            return False, ERR_FILE_NOT_OPEN, f"ERROR(15): {file_id} not open for pid {pid}"
        mode = entry.open_handles[pid]
        if mode in (OpenMode.LOCKED, OpenMode.READONLY):
            # MP/M II Fn 42 specification: no-op success for CP/M compatibility
            return True, ERR_OK, f"no-op lock in {mode.name} mode"

        targets = range(record_no, record_no + max(1, count))
        for rec in targets:
            owner = entry.record_locks.get(rec)
            if owner is not None and owner != pid:
                return False, ERR_RECORD_LOCKED, f"record {file_id}[{rec}] locked by pid {owner}"
        for rec in targets:
            entry.record_locks[rec] = pid
        return True, ERR_OK, f"locked {file_id}[{record_no}..{record_no + max(1, count) - 1}]"

    def unlock_record(self, pid: int, file_id: str, record_no: int, count: int = 1) -> tuple[bool, int, str]:
        """BDOS Fn 43: UNLOCK RECORD."""
        entry = self._files.get(file_id)
        if entry is None or pid not in entry.open_handles:
            return False, ERR_FILE_NOT_OPEN, f"ERROR(15): {file_id} not open for pid {pid}"
        mode = entry.open_handles[pid]
        if mode in (OpenMode.LOCKED, OpenMode.READONLY):
            return True, ERR_OK, f"no-op unlock in {mode.name} mode"

        targets = range(record_no, record_no + max(1, count))
        for rec in targets:
            owner = entry.record_locks.get(rec)
            if owner != pid:
                return False, ERR_RECORD_NOT_LOCKED, f"record {file_id}[{rec}] not owned by pid {pid}"
        for rec in targets:
            del entry.record_locks[rec]
        return True, ERR_OK, f"unlocked {file_id}[{record_no}..{record_no + max(1, count) - 1}]"

    def test_and_write_record(self, pid: int, file_id: str, record_no: int, data: bytes) -> tuple[bool, int, str]:
        """BDOS Fn 41: TEST AND WRITE RECORD (atomic lock check + 128B write)."""
        entry = self._files.get(file_id)
        if entry is None or pid not in entry.open_handles:
            return False, ERR_FILE_NOT_OPEN, f"ERROR(15): {file_id} not open for pid {pid}"
        mode = entry.open_handles[pid]
        if mode == OpenMode.READONLY:
            return False, ERR_FILE_LOCKED, f"{file_id} opened READONLY"
        if mode == OpenMode.SHARED:
            owner = entry.record_locks.get(record_no)
            if owner is not None and owner != pid:
                return False, ERR_RECORD_LOCKED, f"record {file_id}[{record_no}] locked by pid {owner}"
        entry.records[record_no] = data[:128].ljust(128, b"\x00")
        return True, ERR_OK, f"wrote {file_id}[{record_no}]"

    def read_record(self, pid: int, file_id: str, record_no: int) -> tuple[bool, int, bytes]:
        entry = self._files.get(file_id)
        if entry is None or pid not in entry.open_handles:
            return False, ERR_FILE_NOT_OPEN, b""
        return True, ERR_OK, entry.records.get(record_no, b"\x00" * 128)

    def release_process_locks(self, pid: int) -> list[tuple[str, int]]:
        """Release all open handles and record locks owned by a terminating/aborted PD."""
        released: list[tuple[str, int]] = []
        for file_id, entry in self._files.items():
            owned = [rec for rec, owner in entry.record_locks.items() if owner == pid]
            for rec in owned:
                del entry.record_locks[rec]
                released.append((file_id, rec))
            entry.open_handles.pop(pid, None)
        return released

    def has_conflicts(self) -> bool:
        """Check structural invariant I3: no locked-mode overlap or multi-owner records."""
        for entry in self._files.values():
            modes = list(entry.open_handles.values())
            if OpenMode.LOCKED in modes and len(modes) > 1:
                return True
            if OpenMode.READONLY in modes and OpenMode.SHARED in modes:
                return True
            for owner in entry.record_locks.values():
                if owner not in entry.open_handles:
                    return True
        return False

    def snapshot_locks(self) -> dict[str, dict[str, object]]:
        return {
            fid: {
                "open_handles": {str(p): m.name for p, m in e.open_handles.items()},
                "record_locks": {str(r): o for r, o in e.record_locks.items()},
            }
            for fid, e in self._files.items()
        }
