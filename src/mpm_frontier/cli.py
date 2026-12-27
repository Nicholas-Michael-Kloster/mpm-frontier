"""Command-line interface for the mpm-frontier clean-room systems suite.

Subcommands:
  mpm-frontier info [--json]
  mpm-frontier bench --all [--json]
  mpm-frontier prove [--json]
  mpm-frontier run-pl1 <script.pli> [--json]
  mpm-frontier render-vdi [--out <path.json>]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Sequence

from mpm_core import CONSTITUTIONAL_INVARIANTS, FOUNDATIONAL_AXIOM
from mpm_core.kildall_compat import probe_kildall_core_parity
from mpm_frontier import __version__
from mpm_verify.benchmarks import run_all_benchmarks
from mpm_verify.sympy_proofs import verify_all_theorems
from mpm_verify.vdi_telemetry import render_system_telemetry_vdi
from pl1_guard import Pl1SubsetGVm


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for k, v in payload.items():
            print(f"{k}: {v}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mpm-frontier",
        description="Clean-room MP/M I/II/86, Pascal/MT+, and PL/I Subset G frontier runtime suite.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="Show suite metadata, constitutional invariants, and kildall_core parity.")
    p_info.add_argument("--json", action="store_true", dest="as_json")

    p_bench = sub.add_parser("bench", help="Execute adversarial cross-pillar benchmarks (Scenarios A..E).")
    p_bench.add_argument("--all", action="store_true", default=True, help="Run all five scenarios.")
    p_bench.add_argument("--json", action="store_true", dest="as_json")

    p_prove = sub.add_parser("prove", help="Verify zero-residual SymPy theorem packet (T1..T6).")
    p_prove.add_argument("--json", action="store_true", dest="as_json")

    p_pl1 = sub.add_parser("run-pl1", help="Execute a PL/I ANSI Subset G policy/lock script.")
    p_pl1.add_argument("script", type=Path, help="Path to .pli source file.")
    p_pl1.add_argument("--json", action="store_true", dest="as_json")

    p_vdi = sub.add_parser("render-vdi", help="Render verified 15-bit integer GSX/GEM VDI telemetry frame.")
    p_vdi.add_argument("--out", type=Path, default=None, help="Optional output JSON file path.")

    args = parser.parse_args(argv)

    if args.cmd == "info":
        payload = {
            "package": "mpm-frontier",
            "version": __version__,
            "axiom": FOUNDATIONAL_AXIOM,
            "constitutional_invariants": dict(CONSTITUTIONAL_INVARIANTS),
            "kildall_core_parity": probe_kildall_core_parity(),
        }
        _emit(payload, args.as_json)
        return 0

    if args.cmd == "bench":
        report = run_all_benchmarks()
        _emit(report, args.as_json)
        return 0 if report["all_invariants_ok"] else 2

    if args.cmd == "prove":
        report = verify_all_theorems()
        _emit(report, args.as_json)
        return 0 if report["all_verified"] else 2

    if args.cmd == "run-pl1":
        src = args.script.read_text(encoding="utf-8")
        vm = Pl1SubsetGVm(pid=1)
        rep = vm.run(src)
        payload = {
            "ok": rep.ok,
            "aborted": rep.aborted,
            "abort_reason": rep.abort_reason,
            "steps_executed": rep.steps_executed,
            "variables": rep.variables,
            "output": rep.output,
            "condition_events": rep.condition_events,
            "last_oncode": rep.last_oncode,
        }
        _emit(payload, args.as_json)
        return 0 if rep.ok else 1

    if args.cmd == "render-vdi":
        bench = run_all_benchmarks()
        frame = render_system_telemetry_vdi(bench)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(frame, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"out": str(args.out), "verified": frame["verified"], "op_count": frame["op_count"], "vdi_sha384": frame["vdi_sha384"]}, indent=2))
        else:
            print(json.dumps(frame, indent=2))
        return 0 if frame["verified"] else 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
