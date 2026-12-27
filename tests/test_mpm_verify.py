"""Pillar 4 (mpm_verify) benchmarks, VDI telemetry, and CLI tests."""

from __future__ import annotations

import json
from pathlib import Path

from mpm_core import verify_vdi_stream
from mpm_frontier.cli import main as cli_main
from mpm_verify import render_system_telemetry_vdi, run_all_benchmarks


def test_all_five_benchmarks_pass_invariants() -> None:
    report = run_all_benchmarks()
    assert report["scenario_count"] == 5
    assert report["all_invariants_ok"] is True
    by_name = {s["scenario"]: s for s in report["scenarios"]}
    assert by_name["A_ABORT_SAFE_MX_RECLAIM"]["deadlocks"] == 0
    assert by_name["B_PL1_SHARED_RECORD_LOCK_CONTENTION"]["p2_recovered"] is True
    assert by_name["C_PASCAL_MT_BOUNDED_OVERLAY_RAM"]["oversize_rejected_err10"] is True
    assert by_name["D_PL1_FATAL_NON_CONTINUATION"]["safe_goto_ok"] is True
    assert by_name["D_PL1_FATAL_NON_CONTINUATION"]["silent_return_aborted"] is True
    assert by_name["E_RPL_KLOSTER_METACOG_GATING"]["blocked_unsafe_count"] == 3


def test_vdi_telemetry_stream_verified() -> None:
    bench = run_all_benchmarks()
    frame = render_system_telemetry_vdi(bench)
    assert frame["verified"] is True
    ok, msg = verify_vdi_stream(frame["ops"])
    assert ok, msg
    assert len(frame["vdi_sha384"]) == 96


def test_cli_subcommands_end_to_end(tmp_path: Path, capsys) -> None:
    assert cli_main(["info", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["package"] == "mpm-frontier"
    assert info["constitutional_invariants"]["advisory_only"] is True

    assert cli_main(["bench", "--all", "--json"]) == 0
    bench = json.loads(capsys.readouterr().out)
    assert bench["all_invariants_ok"] is True

    assert cli_main(["prove", "--json"]) == 0
    proof = json.loads(capsys.readouterr().out)
    assert proof["all_verified"] is True

    vdi_out = tmp_path / "trace_vdi.json"
    assert cli_main(["render-vdi", "--out", str(vdi_out)]) == 0
    _ = capsys.readouterr()
    assert vdi_out.is_file()
    vdi_data = json.loads(vdi_out.read_text(encoding="utf-8"))
    assert vdi_data["verified"] is True

    example_pli = Path(__file__).resolve().parents[1] / "examples" / "lock_recovery.pli"
    assert cli_main(["run-pl1", str(example_pli), "--json"]) == 0
    pl1_out = json.loads(capsys.readouterr().out)
    assert pl1_out["ok"] is True and pl1_out["variables"]["BUDGET"] == "74.50"
