# mpm-frontier

Clean-room multi-user real-time monitor, bounded fixed-RAM overlay runtime, and dynamically scoped `ON`-condition policy supervisor grounded in four Digital Research primary-source archives (1979-1983): **MP/M I**, **MP/M II / MP/M-86**, **Pascal/MT+**, and **PL/I ANSI Subset G**.

Multi-agent runtimes fail in three recurring ways: aborted processes leak mutexes and deadlock peers, skill/context loading grows without hard memory ceilings, and exception handlers silently resume after arithmetic or policy faults. `mpm-frontier` addresses all three with a loop-free, bounded-time verification wrapper `P' = P -> B` over six Halbwachs past-time safety invariants (`I1..I6`) and exact zero-token Kloster Operational Metacognition gating (`A_tau(p)`, `Phi_4(p)`, Theorem 15 `D_K`).

```text
+-------------------------------------------------------------------------+
|                    P' = P -> B (Halbwachs I1..I6)                       |
|  +------------------------+  +-------------------+  +----------------+  |
|  | Pillar 1: mpm_rtm      |  | Pillar 2:         |  | Pillar 3:      |  |
|  | MP/M I / II / MP/M-86  |  | pascal_mt_rt      |  | pl1_guard      |  |
|  | - PD+UDA prio 0..255   |  | - MODULE/EXTERNAL |  | - Subset G VM  |  |
|  | - Abort-safe MX queues |  | - 15-area/255-ovr |  | - Dynamic ON   |  |
|  | - RPL Fn 151 + A_tau   |  | - ROM/RAM split   |  | - Fatal abort  |  |
|  | - Record locks Fn 41-43|  | - IRQ [0..7] +BCD |  | - FIXED DEC    |  |
|  +-----------+------------+  +---------+---------+  +-------+--------+  |
|              +-------------------------+--------------------+           |
|                                        v                                |
|  Layer 0: mpm_core (kildall_core API-compatible: PreDelay, Never/Since, |
|           A_tau/Phi_4/D_K, AccessManagerBTree + SHA-384 FDR, 15-bit VDI)|
+-------------------------------------------------------------------------+
```

## Core Symbols and Invariants

- `A_tau(p) = |{x in X : p(x) > tau}|`: strict superlevel-set volume at pre-declared threshold `tau` (default `0.15`).
- `Phi_4(p) = (sum_x p(x)^4)^(1/4)`: exact quartic sharpness (default commit floor `0.65`).
- `pre(state)`: explicit synchronous unit delay preventing instantaneous algebraic feedback cycles.
- `I1_NO_MX_DEADLOCK_ON_ABORT`: no terminated or aborted Process Descriptor (`PD`) retains ownership of any `MX` queue, `RPL` serial token, or record lock (`Fn 143` / `Fn 157`).
- `I2_NO_PRIORITY_CYCLE_OR_STARVATION`: priority dispatch (`0..255`, equal-priority round-robin) latches `pre(running_pid)` and keeps a runnable `IDLE` process (`255`).
- `I3_NO_RECORD_LOCK_CONFLICT`: `LOCKED` files reject concurrent openers; `SHARED` files enforce single-owner `(file_id, record_no)` mutual exclusion (`Fn 41-43`).
- `I4_NO_OVERLAY_OR_BANK_OVERFLOW`: `root_bytes + sum(slot_bytes) <= ram_ceiling_bytes` across up to `15` areas and `255` overlays; memory banks stay disjoint below Common Memory.
- `I5_NO_SILENT_ARITHMETIC_CONTINUATION`: PL/I fatal conditions (`FIXEDOVERFLOW`, `OVERFLOW`, `UNDERFLOW`, `ZERODIVIDE`, `ERROR`, safety faults) terminate execution unless the `ON`-unit transfers control via explicit `GOTO <label>`.
- `I6_NO_AMBIGUOUS_RPL_EXECUTION`: privileged `Fn 151 CALL RPL` capability tools execute only when `A_tau(p) == 1`, `Phi_4(p) >= 0.65`, and caller taint is trusted (`0`).

## Primary-Source Grounding

All kernel syscall numbers, error codes, and language rules are verified against 19 read-only Digital Research manuals (`3,315` pages) cataloged by SHA-256 metadata in `specs/dri_spec_catalog.json` and summarized in `docs/DRI_PRIMARY_SOURCE_SPEC_ATLAS.md`. Zero proprietary Digital Research source code, binaries, or copyrighted manual scans are included in this repository.

| Component | Source Archive | Key Verified Mechanisms |
| :--- | :--- | :--- |
| `src/mpm_core` | Layer 0 (`kildall_core` parity) | `PreDelay`, `VerificationWrapper`, `A_tau`/`Phi_4`/`D_K`, `AccessManagerBTree`, `Sha384FlightDataRecorder`, 15-bit integer VDI (`0..32767` NDC) |
| `src/mpm_rtm` | `mpm_I`, `mpm_II`, `mpm-86` | `PD`+`UDA`, `Flag 1` (`16 ms`) / `Flag 2` (`1 s`), circular (`0..2 B`) and linked (`>= 3 B`) queues, abort-safe `MX` queues, `Fn 151` serial/concurrent `RPL`, `Fn 41-43` record locking, `MEMSEG`/`MCB` |
| `src/pascal_mt_rt` | `pascal_MT+` | `MODULE`/`EXTERNAL` 7-char linker, `15`-area / `255`-overlay fixed-RAM manager (`ERROR(10)`/`ERROR(11)`), ROM/RAM split, `PROCEDURE INTERRUPT [0..7]`, exact `BCD`, `TSTBIT`/`SETBIT`/`CLRBIT`, `@CHK`/`@ERR` (`1..7`) |
| `src/pl1_guard` | `pl1` (PL/I-80 & ANSI Subset G) | Call-stack `ON`/`SIGNAL`/`REVERT`/`ONCODE()`, fatal non-continuation (`p. 104`), `FIXED DECIMAL(p,q)`, `PICTURE`, `AREA`-bounded `BASED(ptr)`, Subset G VM wired to `mpm_rtm` locks |
| `src/mpm_verify` & `ui/` | Cross-pillar verification | Halbwachs `I1..I6` wrapper, SymPy `T1..T6` proofs, Scenarios `A..E`, integer VDI telemetry exporter, zero-CDN Canvas 2D inspector (`ui/index.html`) |

## Installation and CLI Usage

```bash
python3 -m pip install --no-deps --no-build-isolation -e .

# Inspect package metadata, constitutional invariants, and kildall_core parity
mpm-frontier info --json

# Verify all 6 zero-residual SymPy theorems (T1..T6)
mpm-frontier prove --json

# Execute cross-pillar adversarial benchmarks (Scenarios A..E)
mpm-frontier bench --all --json

# Run a PL/I ANSI Subset G policy and record-lock script
mpm-frontier run-pl1 examples/lock_recovery.pli --json

# Emit verified 15-bit integer GSX/GEM VDI telemetry JSON (loadable in ui/index.html)
mpm-frontier render-vdi --out /tmp/mpm_frontier_vdi.json
```

## Measured Verification Results

Measured locally on Python `3.14.4`, `pytest 9.1.1`, and `SymPy 1.14.0`:

| Gate | Scope | Measured Outcome |
| :--- | :--- | :--- |
| Unit, Integration & `kildall_core` Parity | `tests/test_*.py` (`6` suites) | `24/24` passed (`1.76 s`), `7/7` cross-repo `kildall_core` checks verified |
| SymPy Formal Proofs | `T1..T6` (`src/mpm_verify/sympy_proofs.py`) | `6/6` verified with exact symbolic `residual == 0` |
| Scenario A (`MX` Abort Reclamation) | `8` concurrent agent `PD`s, `Fn 157` abort | `0` deadlocks, automatic handoff to highest-priority waiter (`pid 3`), `16` FDR records verified |
| Scenario B (PL/I Shared Record Locks) | Concurrent `ENVIRONMENT(SHARED)` scripts | `P2` trapped `ON LOCK_CONFLICT`, recovered on record `5`, `0` lock conflicts |
| Scenario C (Pascal/MT+ Overlay RAM) | `32` overlays (`221,184 B` = `4.5x` ceiling) | Peak resident `44,032 B <= 49,152 B`, `60` swaps, oversized overlay rejected (`ERROR(10)`) |
| Scenario D (PL/I Fatal Non-Continuation) | `FIXEDOVERFLOW(1)` vs `ZERODIVIDE(1)` | Explicit `GOTO` recovered cleanly; normal return from fatal `ON`-unit forced abort |
| Scenario E (`RPL Fn 151` Kloster Gate) | Trusted sharp vs ambiguous / abstain / taint | Trusted sharp allowed (`1/1`), unsafe calls blocked (`3/3`) |
| 15-Bit Integer VDI Telemetry | `mpm-frontier render-vdi` + `ui/*.js` | `46` verified integer VDI opcodes (`0..32767` NDC), `node --check` passed |

## Scope Boundaries and Constitutional Invariants

- **Foundational Axiom:** `measurement != evidence != belief update != action`.
- **Scope Limit:** `mpm-frontier` is a clean-room behavioral, scheduling, memory-ceiling, and exception-supervision model in Python. It does not execute raw 8080/Z80/8086 binary opcodes, nor does it certify arbitrary neural network weights as safe against undisclosed runtime triggers.
- **Constitutional Invariants:** `advisory_only=True`, `clinical_action_authorized=False`, `cure_claim=False`, `wet_lab_validation_required=True`, `sentience_claimed=False`, `zoe_clone_claimed=False`, `l5_agi_qualified=False`, `flight_control_authorized=False`.

## License

Apache License 2.0. See `LICENSE`.
