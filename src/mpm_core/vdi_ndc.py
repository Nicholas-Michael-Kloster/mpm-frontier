"""Clean-room 15-bit integer GSX / GEM VDI display-list compiler (0..32767 NDC).

API-compatible with kildall_core.vdi_ndc. Emits integer Normalized Device
Coordinates strictly in [0, 32767] with zero floating-point payload values.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Iterable, Sequence

NDC_MIN = 0
NDC_MAX = 32767

OP_V_OPNWK = 0x01
OP_V_CLSWK = 0x02
OP_V_CLRWK = 0x03
OP_V_UPDWK = 0x04
OP_V_PLINE = 0x06
OP_V_PMARKER = 0x07
OP_V_GTEXT = 0x08
OP_V_FILLAREA = 0x09
OP_V_GDP = 0x0B
OP_VS_CLIP = 0x81

GDP_BAR = 1
GDP_ARC = 2
GDP_CIRCLE = 4

STYLE_SOLID = 1
STYLE_DASH = 2
STYLE_DOT = 3

COLOR_BG = 0
COLOR_PRIMARY = 1
COLOR_ACCENT = 2
COLOR_WARN = 3
COLOR_ALERT = 4
COLOR_MUTED = 5
COLOR_CYAN = 6
COLOR_INK = 7


def clamp_ndc(value: int | float) -> int:
    iv = int(round(value))
    if iv < NDC_MIN:
        return NDC_MIN
    if iv > NDC_MAX:
        return NDC_MAX
    return iv


_INSIDE = 0
_LEFT = 1
_RIGHT = 2
_BOTTOM = 4
_TOP = 8


def _outcode(x: int, y: int, xmin: int, ymin: int, xmax: int, ymax: int) -> int:
    code = _INSIDE
    if x < xmin:
        code |= _LEFT
    elif x > xmax:
        code |= _RIGHT
    if y < ymin:
        code |= _BOTTOM
    elif y > ymax:
        code |= _TOP
    return code


def clip_segment_ndc(
    x0: int | float,
    y0: int | float,
    x1: int | float,
    y1: int | float,
    xmin: int = NDC_MIN,
    ymin: int = NDC_MIN,
    xmax: int = NDC_MAX,
    ymax: int = NDC_MAX,
) -> tuple[int, int, int, int] | None:
    fx0, fy0, fx1, fy1 = float(x0), float(y0), float(x1), float(y1)
    c0 = _outcode(int(round(fx0)), int(round(fy0)), xmin, ymin, xmax, ymax)
    c1 = _outcode(int(round(fx1)), int(round(fy1)), xmin, ymin, xmax, ymax)

    for _ in range(16):
        if not (c0 | c1):
            return (
                max(xmin, min(xmax, int(round(fx0)))),
                max(ymin, min(ymax, int(round(fy0)))),
                max(xmin, min(xmax, int(round(fx1)))),
                max(ymin, min(ymax, int(round(fy1)))),
            )
        if c0 & c1:
            return None
        cout = c0 if c0 else c1
        dx = fx1 - fx0
        dy = fy1 - fy0
        if cout & _TOP:
            if dy == 0.0:
                return None
            nx = fx0 + dx * (ymax - fy0) / dy
            ny = float(ymax)
        elif cout & _BOTTOM:
            if dy == 0.0:
                return None
            nx = fx0 + dx * (ymin - fy0) / dy
            ny = float(ymin)
        elif cout & _RIGHT:
            if dx == 0.0:
                return None
            ny = fy0 + dy * (xmax - fx0) / dx
            nx = float(xmax)
        else:
            if dx == 0.0:
                return None
            ny = fy0 + dy * (xmin - fx0) / dx
            nx = float(xmin)

        if cout == c0:
            fx0, fy0 = nx, ny
            c0 = _outcode(int(round(fx0)), int(round(fy0)), xmin, ymin, xmax, ymax)
        else:
            fx1, fy1 = nx, ny
            c1 = _outcode(int(round(fx1)), int(round(fy1)), xmin, ymin, xmax, ymax)
    return None


@dataclass(frozen=True)
class VdiOp:
    """Single immutable integer VDI opcode record."""

    op: int
    sub: int = 0
    color: int = COLOR_PRIMARY
    style: int = STYLE_SOLID
    pts: tuple[int, ...] = ()
    intin: tuple[int, ...] = ()
    text: str = ""

    def to_dict(self) -> dict[str, Any]:
        rec: dict[str, Any] = {
            "op": self.op,
            "sub": self.sub,
            "c": self.color,
            "st": self.style,
            "pts": list(self.pts),
        }
        if self.intin:
            rec["in"] = list(self.intin)
        if self.text:
            rec["txt"] = self.text
        return rec

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "VdiOp":
        pts = tuple(int(v) for v in raw.get("pts", ()))
        for v in pts:
            if v < NDC_MIN or v > NDC_MAX:
                raise ValueError(f"VDI coordinate out of 15-bit NDC range: {v}")
        return cls(
            op=int(raw["op"]),
            sub=int(raw.get("sub", 0)),
            color=int(raw.get("c", COLOR_PRIMARY)),
            style=int(raw.get("st", STYLE_SOLID)),
            pts=pts,
            intin=tuple(int(v) for v in raw.get("in", ())),
            text=str(raw.get("txt", "")),
        )


class VdiDisplayList:
    """Deterministic builder for a 15-bit integer GSX / GEM VDI display list."""

    def __init__(self, device_id: str = "vdi01:", clear: bool = True) -> None:
        self.device_id = device_id
        self._ops: list[VdiOp] = []
        self._clip: tuple[int, int, int, int] = (NDC_MIN, NDC_MIN, NDC_MAX, NDC_MAX)
        self._clip_enabled: bool = False
        self.v_opnwk()
        if clear:
            self.v_clrwk()

    @property
    def ops(self) -> tuple[VdiOp, ...]:
        return tuple(self._ops)

    def v_opnwk(self) -> None:
        self._ops.append(VdiOp(op=OP_V_OPNWK, intin=(1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0), text=self.device_id))

    def v_clrwk(self) -> None:
        self._ops.append(VdiOp(op=OP_V_CLRWK, color=COLOR_BG))

    def v_updwk(self) -> None:
        self._ops.append(VdiOp(op=OP_V_UPDWK))

    def v_clswk(self) -> None:
        self._ops.append(VdiOp(op=OP_V_CLSWK))

    def vs_clip(self, enabled: bool, x0: int = NDC_MIN, y0: int = NDC_MIN, x1: int = NDC_MAX, y1: int = NDC_MAX) -> None:
        cx0, cy0 = clamp_ndc(min(x0, x1)), clamp_ndc(min(y0, y1))
        cx1, cy1 = clamp_ndc(max(x0, x1)), clamp_ndc(max(y0, y1))
        self._clip = (cx0, cy0, cx1, cy1)
        self._clip_enabled = bool(enabled)
        self._ops.append(VdiOp(op=OP_VS_CLIP, pts=(cx0, cy0, cx1, cy1), intin=(1 if enabled else 0,)))

    def v_pline(
        self,
        points: Sequence[tuple[int | float, int | float]],
        color: int = COLOR_PRIMARY,
        style: int = STYLE_SOLID,
        clip_to_rect: bool = False,
    ) -> None:
        if len(points) < 2:
            return
        if clip_to_rect and self._clip_enabled:
            xmin, ymin, xmax, ymax = self._clip
            for idx in range(len(points) - 1):
                seg = clip_segment_ndc(
                    points[idx][0], points[idx][1], points[idx + 1][0], points[idx + 1][1],
                    xmin, ymin, xmax, ymax,
                )
                if seg is not None:
                    self._ops.append(VdiOp(op=OP_V_PLINE, color=color, style=style, pts=seg))
            return
        flat: list[int] = []
        for px, py in points:
            flat.append(clamp_ndc(px))
            flat.append(clamp_ndc(py))
        self._ops.append(VdiOp(op=OP_V_PLINE, color=color, style=style, pts=tuple(flat)))

    def v_pmarker(
        self,
        points: Sequence[tuple[int | float, int | float]],
        marker_type: int = 2,
        color: int = COLOR_ACCENT,
    ) -> None:
        if not points:
            return
        flat: list[int] = []
        for px, py in points:
            flat.append(clamp_ndc(px))
            flat.append(clamp_ndc(py))
        self._ops.append(VdiOp(op=OP_V_PMARKER, color=color, pts=tuple(flat), intin=(int(marker_type),)))

    def v_gtext(
        self,
        x: int | float,
        y: int | float,
        text: str,
        color: int = COLOR_PRIMARY,
        scale: int = 1,
        align: int = 0,
    ) -> None:
        clean_text = text.replace("\u2014", "-")
        self._ops.append(
            VdiOp(
                op=OP_V_GTEXT,
                color=color,
                pts=(clamp_ndc(x), clamp_ndc(y)),
                intin=(max(1, int(scale)), int(align)),
                text=clean_text,
            )
        )

    def v_fillarea(
        self,
        points: Sequence[tuple[int | float, int | float]],
        color: int = COLOR_ACCENT,
        style: int = STYLE_SOLID,
    ) -> None:
        if len(points) < 3:
            return
        flat: list[int] = []
        for px, py in points:
            flat.append(clamp_ndc(px))
            flat.append(clamp_ndc(py))
        self._ops.append(VdiOp(op=OP_V_FILLAREA, color=color, style=style, pts=tuple(flat)))

    def v_bar(
        self,
        x0: int | float,
        y0: int | float,
        x1: int | float,
        y1: int | float,
        color: int = COLOR_ACCENT,
        style: int = STYLE_SOLID,
    ) -> None:
        bx0, by0 = clamp_ndc(min(x0, x1)), clamp_ndc(min(y0, y1))
        bx1, by1 = clamp_ndc(max(x0, x1)), clamp_ndc(max(y0, y1))
        self._ops.append(VdiOp(op=OP_V_GDP, sub=GDP_BAR, color=color, style=style, pts=(bx0, by0, bx1, by1)))

    def v_arc(
        self,
        cx: int | float,
        cy: int | float,
        radius: int | float,
        beg_tenths_deg: int,
        end_tenths_deg: int,
        color: int = COLOR_PRIMARY,
    ) -> None:
        self._ops.append(
            VdiOp(
                op=OP_V_GDP,
                sub=GDP_ARC,
                color=color,
                pts=(clamp_ndc(cx), clamp_ndc(cy)),
                intin=(clamp_ndc(radius), int(beg_tenths_deg), int(end_tenths_deg)),
            )
        )

    def v_circle(
        self,
        cx: int | float,
        cy: int | float,
        radius: int | float,
        color: int = COLOR_PRIMARY,
    ) -> None:
        self._ops.append(
            VdiOp(
                op=OP_V_GDP,
                sub=GDP_CIRCLE,
                color=color,
                pts=(clamp_ndc(cx), clamp_ndc(cy)),
                intin=(clamp_ndc(radius),),
            )
        )

    def finalize(self) -> list[dict[str, Any]]:
        if not self._ops or self._ops[-1].op != OP_V_UPDWK:
            self.v_updwk()
        return [op.to_dict() for op in self._ops]

    def canonical_bytes(self) -> bytes:
        payload = self.finalize()
        return json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=True).encode("ascii")

    def sha384(self) -> str:
        return hashlib.sha384(self.canonical_bytes()).hexdigest()


def verify_vdi_stream(ops: Iterable[dict[str, Any]]) -> tuple[bool, str]:
    valid_ops = {
        OP_V_OPNWK, OP_V_CLSWK, OP_V_CLRWK, OP_V_UPDWK,
        OP_V_PLINE, OP_V_PMARKER, OP_V_GTEXT, OP_V_FILLAREA,
        OP_V_GDP, OP_VS_CLIP,
    }
    count = 0
    for raw in ops:
        count += 1
        op = raw.get("op")
        if not isinstance(op, int) or op not in valid_ops:
            return False, f"invalid VDI opcode: {op!r}"
        pts = raw.get("pts", [])
        if not isinstance(pts, list) or len(pts) % 2 != 0:
            return False, f"malformed pts array for opcode {op:#x}"
        for coord in pts:
            if not isinstance(coord, int) or isinstance(coord, bool):
                return False, f"non-integer NDC coordinate: {coord!r}"
            if coord < NDC_MIN or coord > NDC_MAX:
                return False, f"NDC coordinate out of range [0, 32767]: {coord}"
    if count == 0:
        return False, "empty VDI stream"
    return True, f"ok ({count} integer VDI ops)"
