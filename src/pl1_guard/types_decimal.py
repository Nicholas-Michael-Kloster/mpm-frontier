"""PL/I ANSI Subset G Exact FIXED DECIMAL(p, q) Arithmetic & PICTURE Formatter.

Primary-source grounding:
  - PL1_Language_Reference_Manual_Oct82.pdf (Sec 3.2 Fixed Decimal, Table 9-2
    FIXEDOVERFLOW(1) & ZERODIVIDE(1), Ch. 11 PICTURE Format Characters)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_DOWN

from pl1_guard.conditions import (
    COND_ERROR,
    COND_FIXEDOVERFLOW,
    COND_ZERODIVIDE,
    Pl1ConditionSignal,
)


@dataclass(frozen=True)
class FixedDecimal:
    """Exact PL/I FIXED DECIMAL(p, q) numeric value with overflow/zero-divide signals."""

    value: Decimal
    precision: int = 10
    scale: int = 2

    def __post_init__(self) -> None:
        if not (1 <= self.precision <= 15):
            raise ValueError(f"PL/I FIXED DECIMAL precision must be in 1..15, got {self.precision}")
        if not (0 <= self.scale <= self.precision):
            raise ValueError(f"scale {self.scale} must lie in 0..precision ({self.precision})")
        self._check_bounds(self.value, self.precision, self.scale)

    @staticmethod
    def _check_bounds(val: Decimal, precision: int, scale: int) -> None:
        int_digits = precision - scale
        limit = Decimal(10) ** int_digits
        if abs(val) >= limit:
            raise Pl1ConditionSignal(
                COND_FIXEDOVERFLOW,
                1,
                f"|{val}| >= 10^{int_digits} for FIXED DECIMAL({precision},{scale})",
            )

    @classmethod
    def from_value(cls, raw: str | int | Decimal, precision: int = 10, scale: int = 2) -> "FixedDecimal":
        try:
            d = Decimal(str(raw))
        except InvalidOperation as exc:
            raise Pl1ConditionSignal(COND_ERROR, 1, f"data conversion failed for {raw!r}") from exc
        q = Decimal(10) ** (-scale)
        quantized = d.quantize(q, rounding=ROUND_DOWN)
        return cls(quantized, precision=precision, scale=scale)

    def _binary_res(self, result: Decimal, other: "FixedDecimal") -> "FixedDecimal":
        p = max(self.precision, other.precision)
        s = max(self.scale, other.scale)
        q = Decimal(10) ** (-s)
        quant = result.quantize(q, rounding=ROUND_DOWN)
        return FixedDecimal(quant, precision=p, scale=s)

    def __add__(self, other: "FixedDecimal") -> "FixedDecimal":
        return self._binary_res(self.value + other.value, other)

    def __sub__(self, other: "FixedDecimal") -> "FixedDecimal":
        return self._binary_res(self.value - other.value, other)

    def __mul__(self, other: "FixedDecimal") -> "FixedDecimal":
        return self._binary_res(self.value * other.value, other)

    def __truediv__(self, other: "FixedDecimal") -> "FixedDecimal":
        if other.value == 0:
            raise Pl1ConditionSignal(COND_ZERODIVIDE, 1, "FIXED DECIMAL division by zero")
        return self._binary_res(self.value / other.value, other)

    def __str__(self) -> str:
        return f"{self.value:.{self.scale}f}"


class PictureSpec:
    """Clean-room PL/I Subset G PICTURE numeric/character formatter (Ch. 11)."""

    ALLOWED_CHARS = frozenset("9ZV.,S+-$XA")

    def __init__(self, spec: str) -> None:
        if not spec or any(ch not in self.ALLOWED_CHARS for ch in spec):
            raise Pl1ConditionSignal(COND_ERROR, 6, f"invalid PICTURE format item: {spec!r}")
        self.spec = spec

    def format_decimal(self, val: FixedDecimal | Decimal | str) -> str:
        d = val.value if isinstance(val, FixedDecimal) else Decimal(str(val))
        neg = d < 0
        abs_d = abs(d)

        # Split picture at V or literal '.'
        if "V" in self.spec:
            int_pic, frac_pic = self.spec.split("V", 1)
            emit_dot = False
        elif "." in self.spec:
            int_pic, frac_pic = self.spec.split(".", 1)
            emit_dot = True
        else:
            int_pic, frac_pic = self.spec, ""
            emit_dot = False

        int_slots = sum(1 for ch in int_pic if ch in ("9", "Z"))
        frac_slots = sum(1 for ch in frac_pic if ch in ("9", "Z"))

        q = Decimal(10) ** (-frac_slots) if frac_slots else Decimal(1)
        quant = abs_d.quantize(q, rounding=ROUND_DOWN)
        raw_str = f"{quant:.{frac_slots}f}" if frac_slots else f"{int(quant)}"
        if "." in raw_str:
            int_digits_str, frac_digits_str = raw_str.split(".", 1)
        else:
            int_digits_str, frac_digits_str = raw_str, ""

        if len(int_digits_str) > int_slots:
            raise Pl1ConditionSignal(
                COND_FIXEDOVERFLOW,
                1,
                f"value {d} overflows PICTURE '{self.spec}' ({int_slots} integer digits)",
            )

        padded_int = int_digits_str.rjust(int_slots, "0")
        out: list[str] = []
        d_idx = 0
        seen_nonzero = False
        for ch in int_pic:
            if ch == "S":
                out.append("-" if neg else "+")
            elif ch == "-":
                out.append("-" if neg else " ")
            elif ch == "+":
                out.append("+" if not neg else " ")
            elif ch == "$":
                out.append("$")
            elif ch == ",":
                out.append("," if seen_nonzero else " ")
            elif ch == "9":
                digit = padded_int[d_idx]
                d_idx += 1
                if digit != "0":
                    seen_nonzero = True
                out.append(digit)
            elif ch == "Z":
                digit = padded_int[d_idx]
                d_idx += 1
                if digit != "0" or seen_nonzero:
                    seen_nonzero = True
                    out.append(digit)
                else:
                    out.append(" ")
            else:
                out.append(ch)

        if emit_dot:
            out.append(".")
        f_idx = 0
        for ch in frac_pic:
            if ch in ("9", "Z"):
                out.append(frac_digits_str[f_idx] if f_idx < len(frac_digits_str) else "0")
                f_idx += 1
            else:
                out.append(ch)
        return "".join(out)
