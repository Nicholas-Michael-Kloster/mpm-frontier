"""Zero-residual SymPy theorem packet verification tests (T1..T6)."""

from __future__ import annotations

from mpm_verify.sympy_proofs import verify_all_theorems


def test_all_six_sympy_theorems_zero_residual() -> None:
    report = verify_all_theorems()
    assert report["theorem_count"] == 6
    assert report["verified_count"] == 6
    assert report["all_verified"] is True
    for thm in report["theorems"]:
        assert thm["verified"] is True, f"Failed theorem: {thm}"
        assert thm["residual"] == 0
