"""Exact zero-token Operational Metacognition calculus (kildall_core API-compatible).

Canonical definitions:
  A_tau(p) = |{x in X : p(x) > tau}| = sum_{x in X} 1[p(x) > tau]   (strict >)
  Phi_4(p) = M_4^(1/4)(p) = (sum_{x in X} p(x)^4)^(1/4)
           = (4 * integral_0^1 tau^3 A_tau(p) d(tau))^(1/4)         (exact sorted-knot quadrature)
  K_phi(p) = integral_0^1 phi'(tau) A_tau(p) d(tau)
  D_K(p_1..p_m) = K_phi(mean(p)) - (1/m) * sum_i K_phi(p_i) >= 0    (Theorem 15 Jensen disagreement)

Advisory-only framing: measurement != evidence != belief update != action.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Sequence


def normalize_distribution(probs: Sequence[float]) -> tuple[float, ...]:
    """Validate and normalize a nonnegative discrete probability vector."""
    if not probs:
        raise ValueError("probability vector cannot be empty")
    vals = [float(p) for p in probs]
    if any(not math.isfinite(p) or p < 0.0 for p in vals):
        raise ValueError("probabilities must be finite and nonnegative")
    total = sum(vals)
    if total <= 0.0:
        raise ValueError("probability vector sum must be strictly positive")
    return tuple(p / total for p in vals)


def accessible_volume(probs: Sequence[float], tau: float) -> int:
    """Strict superlevel-set volume A_tau(p) = |{x : p(x) > tau}|."""
    p = normalize_distribution(probs)
    return sum(1 for v in p if v > tau)


def quartic_sharpness(probs: Sequence[float]) -> float:
    """Exact quartic sharpness Phi_4(p) = M_4^(1/4)(p) = (sum p_i^4)^(1/4)."""
    p = normalize_distribution(probs)
    return sum(v ** 4 for v in p) ** 0.25


def lebesgue_k_phi(probs: Sequence[float], phi: Callable[[float], float]) -> float:
    """Exact sorted-knot Lebesgue integral K_phi(p) = int_0^1 phi'(tau) A_tau(p) d(tau)."""
    p = normalize_distribution(probs)
    knots = sorted(set([0.0] + list(p)))
    total = 0.0
    for idx in range(len(knots) - 1):
        lo = knots[idx]
        hi = knots[idx + 1]
        if hi <= lo:
            continue
        mid = 0.5 * (lo + hi)
        a_mid = sum(1 for v in p if v > mid)
        total += a_mid * (phi(hi) - phi(lo))
    return total


def shannon_entropy(probs: Sequence[float]) -> float:
    """Shannon entropy H(p) via exact sorted-knot Lebesgue integral with phi(u) = -u ln(u)."""
    def _phi_shannon(u: float) -> float:
        return 0.0 if u <= 0.0 else -u * math.log(u)

    return max(0.0, lebesgue_k_phi(probs, _phi_shannon))


def kloster_jensen_disagreement(
    distributions: Sequence[Sequence[float]],
    kernel: str = "shannon",
) -> float:
    """Theorem 15 Kloster-Jensen multi-agent disagreement D_K(p_1..p_m) >= 0."""
    if not distributions:
        raise ValueError("at least one distribution required")
    normed = [normalize_distribution(d) for d in distributions]
    dim = len(normed[0])
    if any(len(d) != dim for d in normed):
        raise ValueError("all distributions must share the same support dimension")

    if kernel == "shannon":
        phi = lambda u: 0.0 if u <= 0.0 else -u * math.log(u)
    elif kernel == "quadratic":
        phi = lambda u: u - (u * u)
    elif kernel == "quartic":
        phi = lambda u: u - (u ** 4)
    else:
        raise ValueError(f"unsupported kernel: {kernel}")

    m = len(normed)
    mean_p = tuple(sum(d[i] for d in normed) / m for i in range(dim))
    k_mean = lebesgue_k_phi(mean_p, phi)
    mean_k = sum(lebesgue_k_phi(d, phi) for d in normed) / m
    val = k_mean - mean_k
    return 0.0 if abs(val) < 1e-14 else max(0.0, val)


@dataclass(frozen=True)
class MetacogVerdict:
    """Advisory operational metacognition gate verdict."""

    a_tau: int
    phi_4: float
    entropy: float
    top1_prob: float
    top1_margin: float
    tau: float
    decision: str  # "ANSWER" | "GATHER_MORE" | "ABSTAIN"
    reason: str


def evaluate_metacog_gate(
    probs: Sequence[float],
    tau: float = 0.15,
    phi4_commit: float = 0.65,
) -> MetacogVerdict:
    """Evaluate advisory decision gate under fixed pre-declared tau and phi4_commit."""
    p = normalize_distribution(probs)
    ordered = sorted(p, reverse=True)
    top1 = ordered[0]
    top2 = ordered[1] if len(ordered) > 1 else 0.0
    margin = top1 - top2
    a_t = accessible_volume(p, tau)
    phi4 = quartic_sharpness(p)
    ent = shannon_entropy(p)

    if a_t == 0:
        decision = "ABSTAIN"
        reason = f"empty superlevel set A_{tau:.2f}(p)=0"
    elif a_t >= 2:
        decision = "GATHER_MORE"
        reason = f"multi-modal support A_{tau:.2f}(p)={a_t} >= 2"
    elif phi4 < phi4_commit:
        decision = "GATHER_MORE"
        reason = f"low quartic sharpness Phi_4={phi4:.3f} < {phi4_commit:.2f}"
    else:
        decision = "ANSWER"
        reason = f"single-mode high-sharpness support (A_tau=1, Phi_4={phi4:.3f})"

    return MetacogVerdict(
        a_tau=a_t,
        phi_4=phi4,
        entropy=ent,
        top1_prob=top1,
        top1_margin=margin,
        tau=tau,
        decision=decision,
        reason=reason,
    )
