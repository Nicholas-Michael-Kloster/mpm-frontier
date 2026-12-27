"""Halbwachs synchronous reactive control & past-time observer primitives.

API-compatible with kildall_core.halbwachs. Models Nicolas Halbwachs,
Synchronous Programming of Reactive Systems (1993):
  - PreDelay: explicit pre(x) unit delay on every feedback loop
  - NeverObserver: past-time safety invariant never(bad_event)
  - SinceObserver: past-time temporal property since(hold_cond, trigger_cond)
  - WatchingGuard: Esterel-style strong preemption WATCHING(abort_cond)
  - VerificationWrapper: P' = P -> B invariant observer bundle
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")


class PreDelay(Generic[T]):
    """Synchronous unit delay operator pre(x) with explicit initial value."""

    def __init__(self, initial: T) -> None:
        self._prev: T = initial
        self._tick: int = 0

    @property
    def prev(self) -> T:
        return self._prev

    @property
    def tick(self) -> int:
        return self._tick

    def step(self, current: T) -> T:
        """Return pre(x) from the prior tick and latch current for the next tick."""
        out = self._prev
        self._prev = current
        self._tick += 1
        return out


class NeverObserver:
    """Past-time invariant observer: holds True iff predicate has never been True."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._violated = False
        self._first_violation_tick: int | None = None
        self._violation_count = 0

    @property
    def ok(self) -> bool:
        return not self._violated

    @property
    def violation_count(self) -> int:
        return self._violation_count

    @property
    def first_violation_tick(self) -> int | None:
        return self._first_violation_tick

    def observe(self, bad_condition: bool, tick: int) -> bool:
        if bad_condition:
            if not self._violated:
                self._first_violation_tick = tick
            self._violated = True
            self._violation_count += 1
        return self.ok


class SinceObserver:
    """Past-time operator since(hold_cond, trigger_cond)."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def observe(self, hold_cond: bool, trigger_cond: bool) -> bool:
        if trigger_cond:
            self._active = True
        elif not hold_cond:
            self._active = False
        return self._active


class WatchingGuard:
    """Esterel-style strong preemption WATCHING(abort_cond) -> fallback_mode."""

    def __init__(self, name: str, nominal_mode: str = "NORMAL", fallback_mode: str = "DIRECT_SAFE") -> None:
        self.name = name
        self.nominal_mode = nominal_mode
        self.fallback_mode = fallback_mode
        self._preempted = False
        self._preempt_count = 0
        self._last_reason = ""

    @property
    def preempted(self) -> bool:
        return self._preempted

    @property
    def mode(self) -> str:
        return self.fallback_mode if self._preempted else self.nominal_mode

    @property
    def preempt_count(self) -> int:
        return self._preempt_count

    @property
    def last_reason(self) -> str:
        return self._last_reason

    def step(self, abort_cond: bool, reason: str = "", allow_recovery: bool = False) -> str:
        if abort_cond:
            if not self._preempted:
                self._preempt_count += 1
            self._preempted = True
            self._last_reason = reason or self.name
        elif allow_recovery and self._preempted:
            self._preempted = False
            self._last_reason = ""
        return self.mode


@dataclass(frozen=True)
class WrapperReport:
    """Immutable verdict emitted by a Halbwachs verification wrapper P' = P -> B."""

    tick: int
    all_ok: bool
    violated: tuple[str, ...]
    active_mode: str
    preempted: bool


class VerificationWrapper:
    """Halbwachs Fig. 9.1 verification wrapper P' = P -> B over named NeverObservers."""

    def __init__(self, invariant_names: tuple[str, ...], guard: WatchingGuard | None = None) -> None:
        self.observers: dict[str, NeverObserver] = {name: NeverObserver(name) for name in invariant_names}
        self.guard = guard or WatchingGuard("wrapper_guard")

    def check(
        self,
        tick: int,
        bad_signals: dict[str, bool],
        abort_cond: bool = False,
        abort_reason: str = "",
        allow_recovery: bool = False,
    ) -> WrapperReport:
        violated: list[str] = []
        for name, obs in self.observers.items():
            is_bad = bool(bad_signals.get(name, False))
            if not obs.observe(is_bad, tick):
                violated.append(name)
        mode = self.guard.step(abort_cond=abort_cond, reason=abort_reason, allow_recovery=allow_recovery)
        return WrapperReport(
            tick=tick,
            all_ok=(len(violated) == 0),
            violated=tuple(violated),
            active_mode=mode,
            preempted=self.guard.preempted,
        )
