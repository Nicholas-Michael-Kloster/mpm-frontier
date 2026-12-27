"""Pascal/MT+ Exact BCD Arithmetic, Bit Primitives, and @CHK / @ERR Runtime Guards.

Primary-source grounding:
  - Pascal_MT+_Language_Reference_Manual_Feb83.pdf (TSTBIT, SETBIT, CLRBIT, SHL, SHR, BCD)
  - Pascal_MT+_Language_CPM_Programmers_Guide_Mar83.pdf (Sec 4.6 @CHK/@ERR error codes 1..7)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Callable

# Verified Pascal/MT+ Sec 4.6 @ERR routine codes
ERR_DIV_ZERO = 1
ERR_HEAP_OVERFLOW = 2
ERR_STRING_OVERFLOW = 3
ERR_ARRAY_SUBRANGE = 4
ERR_FP_UNDERFLOW = 5
ERR_FP_OVERFLOW = 6
ERR_TRANSCENDENTAL = 7


class PascalRuntimeError(RuntimeError):
    """Deterministic @ERR runtime fault."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"@ERR({code}): {message}")
        self.code = code
        self.detail = message


def tstbit(value: int, bit: int) -> bool:
    """Pascal/MT+ TSTBIT(value, bit): test bit position in nonnegative integer."""
    if bit < 0 or bit > 63:
        raise PascalRuntimeError(ERR_ARRAY_SUBRANGE, f"bit index {bit} out of 0..63")
    return bool((value >> bit) & 1)


def setbit(value: int, bit: int) -> int:
    """Pascal/MT+ SETBIT(value, bit): return integer with bit set to 1."""
    if bit < 0 or bit > 63:
        raise PascalRuntimeError(ERR_ARRAY_SUBRANGE, f"bit index {bit} out of 0..63")
    return value | (1 << bit)


def clrbit(value: int, bit: int) -> int:
    """Pascal/MT+ CLRBIT(value, bit): return integer with bit cleared to 0."""
    if bit < 0 or bit > 63:
        raise PascalRuntimeError(ERR_ARRAY_SUBRANGE, f"bit index {bit} out of 0..63")
    return value & ~(1 << bit)


def shl(value: int, shift: int, width: int = 16) -> int:
    mask = (1 << width) - 1
    return (value << shift) & mask


def shr(value: int, shift: int, width: int = 16) -> int:
    mask = (1 << width) - 1
    return (value & mask) >> shift


@dataclass(frozen=True)
class BcdFixed:
    """Exact base-10 Binary-Coded Decimal value with zero IEEE-754 binary drift."""

    value: Decimal
    scale: int = 4

    @classmethod
    def from_str(cls, text: str, scale: int = 4) -> "BcdFixed":
        q = Decimal(10) ** (-scale)
        return cls(Decimal(text).quantize(q, rounding=ROUND_HALF_EVEN), scale=scale)

    def __add__(self, other: "BcdFixed") -> "BcdFixed":
        s = max(self.scale, other.scale)
        q = Decimal(10) ** (-s)
        return BcdFixed((self.value + other.value).quantize(q, rounding=ROUND_HALF_EVEN), scale=s)

    def __sub__(self, other: "BcdFixed") -> "BcdFixed":
        s = max(self.scale, other.scale)
        q = Decimal(10) ** (-s)
        return BcdFixed((self.value - other.value).quantize(q, rounding=ROUND_HALF_EVEN), scale=s)

    def __mul__(self, other: "BcdFixed") -> "BcdFixed":
        s = max(self.scale, other.scale)
        q = Decimal(10) ** (-s)
        return BcdFixed((self.value * other.value).quantize(q, rounding=ROUND_HALF_EVEN), scale=s)

    def __truediv__(self, other: "BcdFixed") -> "BcdFixed":
        if other.value == 0:
            raise PascalRuntimeError(ERR_DIV_ZERO, "BCD division by zero")
        s = max(self.scale, other.scale)
        q = Decimal(10) ** (-s)
        return BcdFixed((self.value / other.value).quantize(q, rounding=ROUND_HALF_EVEN), scale=s)


ErrHandlerFn = Callable[[int, str], bool]   # returns True ONLY if explicitly recovered


class RuntimeGuard:
    """Clean-room Pascal/MT+ @CHK (range) and @ERR (exception) verifier."""

    def __init__(self, *, range_check: bool = True, user_err_handler: ErrHandlerFn | None = None) -> None:
        self.range_check = range_check
        self._user_err_handler = user_err_handler
        self.fault_log: list[tuple[int, str]] = []

    def err(self, code: int, message: str) -> None:
        """@ERR dispatch: consults optional user handler; aborts fail-closed unless recovered."""
        self.fault_log.append((code, message))
        if self._user_err_handler is not None:
            recovered = bool(self._user_err_handler(code, message))
            if recovered:
                return
        raise PascalRuntimeError(code, message)

    def chk_range(self, value: int, low: int, high: int, label: str = "subrange") -> int:
        """@CHK array subscript and subrange assignment guard ($R+ / ERR_ARRAY_SUBRANGE=4)."""
        if self.range_check and not (low <= value <= high):
            self.err(ERR_ARRAY_SUBRANGE, f"{label} value {value} outside [{low}..{high}]")
        return value

    def chk_string_len(self, text: str, max_len: int) -> str:
        if len(text) > max_len:
            self.err(ERR_STRING_OVERFLOW, f"string length {len(text)} > max {max_len}")
        return text

    def safe_div(self, a: float, b: float) -> float:
        if b == 0:
            self.err(ERR_DIV_ZERO, "division by zero")
        return a / b
