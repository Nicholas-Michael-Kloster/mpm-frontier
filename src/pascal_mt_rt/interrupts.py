"""Pascal/MT+ Stand-Alone ROM/RAM Isolation & Vector [0..7] Interrupt Dispatcher.

Primary-source grounding:
  - Pascal_MT+_Language_CPM_Programmers_Guide_Mar83.pdf (Sec 4.3 Interrupt Procedures:
    PROCEDURE INTERRUPT [0..7], register push/pop, reenable interrupts, forbidden from
    direct user calls; Sec 4.5 Stand-alone ROM-based Operation)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


class RomWriteFault(PermissionError):
    """Raised when mutable runtime code attempts to overwrite immutable ROM policy."""


class DirectInterruptCallError(PermissionError):
    """Raised if user code attempts to invoke an INTERRUPT procedure directly."""


class InterruptBudgetExceeded(RuntimeError):
    """Raised if an interrupt handler exceeds its deterministic step/latency bound."""


class RomRamGuard:
    """Strict separation of immutable ROM policy space from mutable RAM scratch state."""

    def __init__(self, rom_policy: dict[str, Any]) -> None:
        self._rom: dict[str, Any] = dict(rom_policy)
        self._ram: dict[str, Any] = {}

    def read_rom(self, key: str) -> Any:
        return self._rom[key]

    def write_rom(self, key: str, value: Any) -> None:
        raise RomWriteFault(f"cannot mutate immutable ROM policy slot '{key}'")

    def read_ram(self, key: str, default: Any = None) -> Any:
        return self._ram.get(key, default)

    def write_ram(self, key: str, value: Any) -> None:
        self._ram[key] = value

    def rom_keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._rom.keys()))


@dataclass
class InterruptHandlerSlot:
    """Registered PROCEDURE INTERRUPT [vec] binding."""

    vector: int
    name: str
    handler: Callable[[dict[str, int], dict[str, Any]], int]   # returns steps executed
    max_steps: int = 64
    invocations: int = 0


class InterruptVectorTable:
    """8080/Z80 Interrupt Vector Table (vectors 0..7) with context save/restore."""

    VALID_VECTORS = range(0, 8)

    def __init__(self) -> None:
        self._vectors: dict[int, InterruptHandlerSlot] = {}
        self.interrupts_enabled: bool = True
        self.register_file: dict[str, int] = {"A": 0, "BC": 0, "DE": 0, "HL": 0, "SP": 0xF000}

    def bind(
        self,
        vector: int,
        name: str,
        handler: Callable[[dict[str, int], dict[str, Any]], int],
        *,
        max_steps: int = 64,
    ) -> InterruptHandlerSlot:
        if vector not in self.VALID_VECTORS:
            raise ValueError(f"interrupt vector must be in 0..7, got {vector}")
        slot = InterruptHandlerSlot(vector=vector, name=name, handler=handler, max_steps=max_steps)
        self._vectors[vector] = slot
        return slot

    def call_from_user_code(self, vector: int) -> None:
        """Pascal/MT+ Sec 4.3 rule: user programs must never call INTERRUPT procedures directly."""
        slot = self._vectors.get(vector)
        label = slot.name if slot else f"vec_{vector}"
        raise DirectInterruptCallError(
            f"direct program call to PROCEDURE INTERRUPT [{vector}] '{label}' is forbidden"
        )

    def raise_hardware_interrupt(self, vector: int, event_payload: dict[str, Any]) -> dict[str, Any]:
        """Dispatch hardware/event interrupt with atomic register push/pop and reenable."""
        if not self.interrupts_enabled:
            return {"handled": False, "reason": "interrupts_masked"}
        slot = self._vectors.get(vector)
        if slot is None:
            return {"handled": False, "reason": f"unbound_vector_{vector}"}

        saved_regs = dict(self.register_file)
        self.interrupts_enabled = False
        try:
            working_regs = dict(self.register_file)
            steps = int(slot.handler(working_regs, dict(event_payload)))
            if steps > slot.max_steps:
                raise InterruptBudgetExceeded(
                    f"INTERRUPT [{vector}] '{slot.name}' used {steps} steps > max {slot.max_steps}"
                )
            slot.invocations += 1
            return {
                "handled": True,
                "vector": vector,
                "handler": slot.name,
                "steps": steps,
                "registers_restored": True,
            }
        finally:
            # Pascal/MT+ Sec 4.3: pop saved registers and reenable interrupts on exit
            self.register_file = saved_regs
            self.interrupts_enabled = True
