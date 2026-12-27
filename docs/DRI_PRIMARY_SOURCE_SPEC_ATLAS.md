# Digital Research Primary-Source Specification Atlas (1979-1983)

This atlas records the exact primary-source constants, kernel structures, compiler directives, and condition codes extracted from 19 Digital Research manuals (`~3,315` pages) spanning four read-only archive directories under `/media/cowboy/research/GEM/DigitalResearch/`. Zero proprietary Digital Research source code or binary artifacts are reproduced in this repository.

## 1. MP/M I, MP/M II, and MP/M-86 Kernel Specification

Primary sources:
- `mpm_I/MPM_1.0_Specification_Aug79.pdf` (84 pages, August 1979)
- `mpm_II/MPM_II_Programmers_Guide_Aug82.pdf` (237 pages, August 1982)
- `mpm_II/MPM_II_System_Implementors_Guide_Aug82.pdf` (173 pages, August 1982)
- `mpm_II/MPM_II_2.1_Release_Notes_1982.pdf` (33 pages, 1982)
- `mpm_II/mpm-86/MPM-86_Users_Guide_Sep81.pdf` (179 pages, September 1981)
- `mpm_II/mpm-86/MPM86_pgmr_Sep81.pdf` (364 pages, September 1981; `INT 0xE0`, `CL` function number, `CX` error code)

### 1.1 Real-Time Monitor (`RTM`) & Process Descriptors (`PD`)
- **Scheduling discipline:** Strict priority dispatching (`0..255`, lower numeric value = higher priority) with equal-priority round-robin and a permanent low-priority `IDLE` process (`255`) guaranteeing a runnable task on every tick.
- **Process states:** `READY`, `RUNNING`, `DELAY` (tick countdown via `Flag 1`, nominally `16 ms` / `60 Hz`), `DQ_WAIT` (queue read), `NQ_WAIT` (queue write), `FLAG_WAIT`, `POLL_WAIT`, `CONSOLE_WAIT`, `TERMINATED`.
- **MP/M-86 `PD` + `UDA`:** 48-byte `PD` (`pdlen = 0x30`) paired with a per-process User Data Area (`UDA`), flags `pf_sys` and `pf_keep` (non-killable system process).

### 1.2 Queue Management, Abort-Safe `MX` Queues, and `RPL` (`Fn 151`)
- **Circular vs. Linked Queues:** Queues with `msg_len` in `{0, 1, 2}` bytes use circular buffers; `msg_len >= 3` bytes use linked message queues (`MAKE QUEUE Fn 134` through `COND WRITE Fn 140`).
- **Abort-Safe Mutual Exclusion (`MX`) Queues:** Named with prefix `MX`, `msg_len = 0`, `nmsgs = 1`. When a process reads the message, the kernel saves its `PD` reference in the queue's 2-byte owner slot. If the owner is aborted (`Fn 157`) or terminated (`Fn 143`) while holding the `MX` token, the nucleus automatically writes the token back to the queue and wakes the highest-priority waiter.
- **Resident Procedure Library (`RPL`, `Fn 151`):** An `RSP` registers a single-message queue holding a procedure handle. Serial procedures write the token back immediately before return; concurrent reentrant procedures write the token back immediately after entry.

### 1.3 Multi-User File & Record Locking and Banked Memory
- **File Open Modes:** `Locked (L)` (exclusive open), `Shared / Unlocked (S)` (multi-user open with record locking), `Readonly (R)` (shared read-only, delete-protected).
- **Verified BDOS/XDOS Syscalls:**
  - `Fn 38 (0x26)` `ACCESS DRIVE` | `Fn 39 (0x27)` `FREE DRIVE`
  - `Fn 41 (0x29)` `TEST AND WRITE RECORD` | `Fn 42 (0x2A)` `LOCK RECORD` | `Fn 43 (0x2B)` `UNLOCK RECORD`
  - `Fn 45 (0x2D)` `SET BDOS ERROR MODE` | `Fn 106 (0x6A)` `SET DEFAULT PASSWORD`
  - `Fn 128 (0x80)` `ABSOLUTE MEMORY` | `Fn 129 (0x81)` `RELOCATABLE MEMORY` | `Fn 130 (0x82)` `MEMORY FREE`
  - `Fn 131 (0x83)` `POLL` | `Fn 132 (0x84)` `FLAG WAIT` | `Fn 133 (0x85)` `FLAG SET`
  - `Fn 134..140 (0x86..0x8C)` `MAKE / OPEN / DELETE / READ / CREAD / WRITE / CWRITE QUEUE`
  - `Fn 141 (0x8D)` `DELAY` | `Fn 142 (0x8E)` `DISPATCH` | `Fn 143 (0x8F)` `TERMINATE PROCESS`
  - `Fn 144 (0x90)` `CREATE PROCESS` | `Fn 145 (0x91)` `SET PRIORITY`
  - `Fn 146..149` `CONSOLE ATTACH / DETACH / SET / ASSIGN` | `Fn 151 (0x97)` `CALL RPL`
  - `Fn 154 (0x9A)` `SYSTEM DATA ADDRESS` | `Fn 156 (0x9C)` `RETURN PD` | `Fn 157 (0x9D)` `ABORT SPECIFIED PROCESS`
- **XIOS Jump Vector (`BIOS+33H..BIOS+48H`):** `SELMEMORY`, `POLLDEVICE`, `STARTCLOCK`, `STOPCLOCK`, `EXITREGION`, `MAXCONSOLE`, `SYSTEMINIT`, `IDLE`.

---

## 2. Pascal/MT+ Language & Runtime Specification

Primary sources:
- `pascal_MT+/Pascal_MT+_Language_Reference_Manual_Feb83.pdf` (154 pages, February 1983)
- `pascal_MT+/Pascal_MT+_Language_CPM_Programmers_Guide_Mar83.pdf` (128 pages, March 1983)

- **Separate Compilation:** `MODULE` / `EXTERNAL` / `MODEND` units linked by name (`7` significant external identifier characters).
- **Overlay System (`Section 3.2.1`):** Up to `255` overlays distributed across up to `15` independent overlay areas; overlays can call root routines and other overlays (including inside the same area) within a fixed RAM budget.
- **Compiler Options (`Table 2-2`):** `$R+/-` (range checking via `@CHK`), `$T+/-` (strict type checking), `$X+/-` (exception checking via `@ERR`), `$S+/-` (recursive/static storage), `$E+/-` (entry points), `$I` (include), `$K` (trim built-ins), `$Z` (stack init), plus stand-alone ROM/RAM code-data separation.
- **Hardware Interrupts (`Section 4.3`):** `PROCEDURE INTERRUPT [<vec>] <name>` (`0..7` for 8080/Z80), register save/restore, reenable on exit, forbidden from direct program call.
- **Runtime `@ERR` Codes (`Section 4.6`):** `1` Divide by 0, `2` Heap overflow, `3` String overflow, `4` Array/subrange check (`@CHK`), `5` FP underflow, `6` FP overflow, `7` 9511 transcendental error; user-supplied `@ERR` hooks supported.
- **Primitives:** `TSTBIT`, `SETBIT`, `CLRBIT`, `SHL`, `SHR`, `INLINE`, `ABSOLUTE`, `ADDR`, and exact `BCD` fixed-point arithmetic.

---

## 3. PL/I-80 and PL/I ANSI Subset G Specification

Primary sources:
- `pl1/PL1_Language_Reference_Manual_Oct82.pdf` (235 pages, October 1982)
- `pl1/PL1_Language_Programmers_Guide_Dec82.pdf` (299 pages, December 1982)
- `pl1/PL1-80_Language_Manual_Dec80.pdf` (115 pages) & `PL1-80_Applications_Guide_Dec80.pdf` (185 pages)

- **Dynamic `ON`-Condition Supervision:** `ON <condition>[(subcode)] <unit>`, `SIGNAL <condition>[(subcode)]`, `REVERT <condition>`, `ONCODE()`, `ONFILE()`, `ONKEY()`. Subcode `0` acts as a wildcard catching `0..255`.
- **Fatal Arithmetic Non-Continuation (`p. 104`):** Arithmetic conditions (`FIXEDOVERFLOW(1)`, `OVERFLOW(1..2)`, `UNDERFLOW(1..2)`, `ZERODIVIDE(1..3)`) are fatal unless the `ON`-unit transfers control via `GOTO <label>`; normal return terminates execution.
- **Verified `Table 9-1` Group A `ERROR` Codes:**
  - `ERROR(1)` Data conversion | `ERROR(2)` I/O stack overflow (>16) | `ERROR(3)` Invalid math arg
  - `ERROR(4)` I/O conflict | `ERROR(5)` Format stack overflow (>32) | `ERROR(6)` Invalid format item
  - `ERROR(7)` Free space exhausted (TPA/AREA)
  - `ERROR(8..12)` Overlay errors: no file (`8`), bad drive (`9`), **size collision (`10`)**, **nesting depth exceeded (`11`)**, read error (`12`)
  - `ERROR(13)` Invalid OS version | `ERROR(14)` Unsuccessful write | **`ERROR(15)` File not open (on `LOCK`/`UNLOCK`)** | `ERROR(16)` File not keyed
- **Exact Data & Storage:** `FIXED DECIMAL(p, q)`, `FIXED BINARY(p)`, `PICTURE` specifications, `BASED(ptr)` / `POINTER` / `ADDR` / `ALLOCATE` / `FREE` / `AREA`, and multi-user `OPEN FILE ... ENVIRONMENT(Locked | Readonly | Shared, Password(level))` bridged to MP/M II `Fn 42`/`43` (`LOCK`/`UNLOCK`).
