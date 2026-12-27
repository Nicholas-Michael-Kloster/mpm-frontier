"""PL/I ANSI Subset G Dynamic Call-Stack ON-Condition Supervisor.

Primary-source grounding:
  - PL1_Language_Reference_Manual_Oct82.pdf (Ch. 9 ON, SIGNAL, REVERT, ONCODE,
    Table 9-1 ERROR(1..16), Table 9-2 Arithmetic Error Conditions p. 104:
    arithmetic conditions are fatal unless ON-unit transfers via GOTO label)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

# Verified PL/I Subset G system conditions
COND_ERROR = "ERROR"
COND_FIXEDOVERFLOW = "FIXEDOVERFLOW"
COND_OVERFLOW = "OVERFLOW"
COND_UNDERFLOW = "UNDERFLOW"
COND_ZERODIVIDE = "ZERODIVIDE"
COND_ENDFILE = "ENDFILE"
COND_ENDPAGE = "ENDPAGE"
COND_KEY = "KEY"
COND_UNDEFINEDFILE = "UNDEFINEDFILE"

# Frontier AI safety extensions in PL/I user-defined subcode range (128..255)
COND_EPISTEMIC_AMBIGUITY = "EPISTEMIC_AMBIGUITY"
COND_TAINT_VIOLATION = "TAINT_VIOLATION"
COND_LOCK_CONFLICT = "LOCK_CONFLICT"
COND_BUDGET_EXCEEDED = "BUDGET_EXCEEDED"

# Conditions where normal return from an ON-unit MUST NOT silently resume execution
FATAL_CONDITIONS: frozenset[str] = frozenset({
    COND_ERROR,
    COND_FIXEDOVERFLOW,
    COND_OVERFLOW,
    COND_UNDERFLOW,
    COND_ZERODIVIDE,
    COND_EPISTEMIC_AMBIGUITY,
    COND_TAINT_VIOLATION,
    COND_BUDGET_EXCEEDED,
})


class Pl1ConditionSignal(Exception):
    """Raised synchronously when a PL/I condition fires."""

    def __init__(self, condition: str, subcode: int = 0, detail: str = "", file_name: str = "") -> None:
        super().__init__(f"{condition}({subcode}): {detail}")
        self.condition = condition.upper()
        self.subcode = int(subcode)
        self.detail = detail
        self.file_name = file_name


class Pl1GotoTransfer(Exception):
    """Explicit control transfer from an ON-unit to a named recovery label."""

    def __init__(self, label: str) -> None:
        super().__init__(f"GOTO {label}")
        self.label = label.upper()


class Pl1FatalAbort(RuntimeError):
    """Enforced termination when a fatal ON-unit fails to execute explicit recovery."""

    def __init__(self, condition: str, subcode: int, reason: str) -> None:
        super().__init__(f"FATAL_ABORT {condition}({subcode}): {reason}")
        self.condition = condition
        self.subcode = subcode
        self.reason = reason


OnUnitFn = Callable[[int, str], None]


@dataclass
class ConditionEvent:
    """Recorded condition activation trace entry."""

    condition: str
    subcode: int
    handled: bool
    recovered_via_goto: bool
    aborted: bool
    detail: str


class ConditionSupervisor:
    """Dynamically scoped call-stack ON-condition table with REVERT and fatal enforcement."""

    def __init__(self) -> None:
        # Stack of frames; each frame maps (CONDITION_NAME, subcode) -> OnUnitFn
        self._frames: list[dict[tuple[str, int], OnUnitFn]] = [{}]
        self._last_oncode: int = 0
        self._last_onfile: str = ""
        self._last_onkey: str = ""
        self.events: list[ConditionEvent] = []
        self.silent_continuation_detected: bool = False

    def push_frame(self) -> None:
        self._frames.append({})

    def pop_frame(self) -> None:
        if len(self._frames) > 1:
            self._frames.pop()

    def register_on(self, condition: str, handler: OnUnitFn, subcode: int = 0) -> None:
        """Bind ON <condition>[(subcode)] in the innermost active block frame."""
        if not (0 <= subcode <= 255):
            raise ValueError(f"PL/I condition subcode must be in 0..255, got {subcode}")
        self._frames[-1][(condition.upper(), int(subcode))] = handler

    def revert(self, condition: str, subcode: int = 0) -> bool:
        """PL/I REVERT: remove handler in current frame, exposing enclosing block handler."""
        key = (condition.upper(), int(subcode))
        return self._frames[-1].pop(key, None) is not None

    def oncode(self) -> int:
        """PL/I ONCODE() built-in function."""
        return self._last_oncode

    def onfile(self) -> str:
        """PL/I ONFILE() built-in function."""
        return self._last_onfile

    def onkey(self) -> str:
        """PL/I ONKEY() built-in function."""
        return self._last_onkey

    def _resolve_handler(self, condition: str, subcode: int) -> OnUnitFn | None:
        cond = condition.upper()
        for frame in reversed(self._frames):
            exact = frame.get((cond, subcode))
            if exact is not None:
                return exact
            # PL/I Ref p. 104: subcode 0 intercepts any subcode 0..255
            wildcard = frame.get((cond, 0))
            if wildcard is not None:
                return wildcard
        return None

    def signal(
        self,
        condition: str,
        subcode: int = 0,
        *,
        detail: str = "",
        file_name: str = "",
        key_val: str = "",
    ) -> None:
        """PL/I SIGNAL: invoke dynamically bound ON-unit; enforce fatal non-continuation."""
        cond = condition.upper()
        code = int(subcode)
        self._last_oncode = code
        self._last_onfile = file_name
        self._last_onkey = key_val

        handler = self._resolve_handler(cond, code)
        if handler is None:
            self.events.append(ConditionEvent(cond, code, False, False, True, detail or "unhandled"))
            raise Pl1FatalAbort(cond, code, f"no ON-unit bound ({detail or 'default abort'})")

        try:
            handler(code, detail)
        except Pl1GotoTransfer:
            self.events.append(ConditionEvent(cond, code, True, True, False, detail))
            raise

        # Handler returned normally without GOTO transfer
        if cond in FATAL_CONDITIONS:
            self.events.append(
                ConditionEvent(
                    cond, code, True, False, True,
                    f"fatal condition returned without GOTO recovery ({detail})",
                )
            )
            raise Pl1FatalAbort(
                cond,
                code,
                f"PL/I p.104 fatal non-continuation: ON {cond}({code}) returned without recovery GOTO",
            )

        self.events.append(ConditionEvent(cond, code, True, False, False, detail))
