"""Layer 0 shared clean-room core for mpm-frontier (kildall_core API-compatible).

Implements verified architectural primitives paired with Halbwachs synchronous
reactive observers (P' = P -> B), exact Kloster Operational Metacognition
equations (A_tau, Phi_4, K_phi, Theorem 15 D_K), Access Manager B-tree SHA-384
Flight Data Recording, and 15-bit integer GSX/GEM VDI display lists.

Zero proprietary Digital Research source code or binaries are contained in this
package. Non-clinical computational research and runtime tooling only.
"""

from __future__ import annotations

CONSTITUTIONAL_INVARIANTS: dict[str, bool] = {
    "advisory_only": True,
    "clinical_action_authorized": False,
    "cure_claim": False,
    "wet_lab_validation_required": True,
    "sentience_claimed": False,
    "zoe_clone_claimed": False,
    "l5_agi_qualified": False,
    "flight_control_authorized": False,
}

FOUNDATIONAL_AXIOM: str = "measurement != evidence != belief update != action"

from mpm_core.fdr_btree import (
    GENESIS_SHA384,
    AccessManagerBTree,
    ChainedRecord,
    Sha384FlightDataRecorder,
)
from mpm_core.halbwachs import (
    NeverObserver,
    PreDelay,
    SinceObserver,
    VerificationWrapper,
    WatchingGuard,
    WrapperReport,
)
from mpm_core.metacog import (
    MetacogVerdict,
    accessible_volume,
    evaluate_metacog_gate,
    kloster_jensen_disagreement,
    lebesgue_k_phi,
    normalize_distribution,
    quartic_sharpness,
    shannon_entropy,
)
from mpm_core.vdi_ndc import (
    COLOR_ACCENT,
    COLOR_ALERT,
    COLOR_BG,
    COLOR_CYAN,
    COLOR_INK,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_WARN,
    GDP_ARC,
    GDP_BAR,
    GDP_CIRCLE,
    NDC_MAX,
    NDC_MIN,
    OP_V_CLRWK,
    OP_V_CLSWK,
    OP_V_FILLAREA,
    OP_V_GDP,
    OP_V_GTEXT,
    OP_V_OPNWK,
    OP_V_PLINE,
    OP_V_PMARKER,
    OP_V_UPDWK,
    OP_VS_CLIP,
    STYLE_DASH,
    STYLE_DOT,
    STYLE_SOLID,
    VdiDisplayList,
    VdiOp,
    clamp_ndc,
    clip_segment_ndc,
    verify_vdi_stream,
)

__all__ = [
    "CONSTITUTIONAL_INVARIANTS",
    "FOUNDATIONAL_AXIOM",
    "GENESIS_SHA384",
    "AccessManagerBTree",
    "ChainedRecord",
    "Sha384FlightDataRecorder",
    "PreDelay",
    "NeverObserver",
    "SinceObserver",
    "WatchingGuard",
    "WrapperReport",
    "VerificationWrapper",
    "MetacogVerdict",
    "normalize_distribution",
    "accessible_volume",
    "quartic_sharpness",
    "lebesgue_k_phi",
    "shannon_entropy",
    "kloster_jensen_disagreement",
    "evaluate_metacog_gate",
    "NDC_MIN",
    "NDC_MAX",
    "OP_V_OPNWK",
    "OP_V_CLSWK",
    "OP_V_CLRWK",
    "OP_V_UPDWK",
    "OP_V_PLINE",
    "OP_V_PMARKER",
    "OP_V_GTEXT",
    "OP_V_FILLAREA",
    "OP_V_GDP",
    "OP_VS_CLIP",
    "GDP_BAR",
    "GDP_ARC",
    "GDP_CIRCLE",
    "STYLE_SOLID",
    "STYLE_DASH",
    "STYLE_DOT",
    "COLOR_BG",
    "COLOR_PRIMARY",
    "COLOR_ACCENT",
    "COLOR_WARN",
    "COLOR_ALERT",
    "COLOR_MUTED",
    "COLOR_CYAN",
    "COLOR_INK",
    "clamp_ndc",
    "clip_segment_ndc",
    "VdiOp",
    "VdiDisplayList",
    "verify_vdi_stream",
]
