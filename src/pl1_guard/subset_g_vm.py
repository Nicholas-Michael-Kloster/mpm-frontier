"""Clean-room Executable PL/I ANSI Subset G Policy & Lock VM.

Parses and executes a deterministic subset of PL/I Subset G statements:
  DECLARE name FIXED DECIMAL(p, q) [= expr];
  ON <cond>[(subcode)] <stmt>;
  REVERT <cond>[(subcode)];
  SIGNAL <cond>[(subcode)];
  OPEN FILE(fid) ENVIRONMENT(LOCKED | SHARED | READONLY);
  CLOSE FILE(fid);
  LOCK(fid, rec);
  UNLOCK(fid, rec);
  OVERLAY(name);
  SET name = expr;   (or name = expr;)
  IF expr THEN <stmt>;
  GOTO label;
  PUT LIST(expr);
  label: <stmt>;

Directly integrates Pillar 1 (mpm_rtm.locks.RecordLockManager) for multi-user
file/record locking and Pillar 2 (pascal_mt_rt.overlays.OverlayManager) for
bounded overlay calls, under strict PL/I ConditionSupervisor enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import re
from typing import Any

from mpm_rtm.locks import ERR_FILE_NOT_OPEN, ERR_RECORD_LOCKED, OpenMode, RecordLockManager
from pascal_mt_rt.overlays import OverlayFault, OverlayManager
from pl1_guard.conditions import (
    COND_ERROR,
    COND_LOCK_CONFLICT,
    ConditionSupervisor,
    Pl1ConditionSignal,
    Pl1FatalAbort,
    Pl1GotoTransfer,
)
from pl1_guard.types_decimal import FixedDecimal


@dataclass
class Pl1ExecutionReport:
    """Structured result of executing a PL/I Subset G program."""

    ok: bool
    aborted: bool
    abort_reason: str
    steps_executed: int
    variables: dict[str, str]
    output: list[str]
    condition_events: list[dict[str, Any]]
    last_oncode: int


@dataclass
class _Statement:
    index: int
    label: str | None
    raw: str


_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")
_DECL_RE = re.compile(
    r"^DECLARE\s+([A-Za-z_][A-Za-z0-9_]*)\s+FIXED\s+DECIMAL\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)(?:\s*=\s*(.+))?$",
    re.IGNORECASE,
)
_ON_RE = re.compile(
    r"^ON\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(\s*(\d+)\s*\))?\s+(.+)$",
    re.IGNORECASE,
)
_REVERT_RE = re.compile(r"^REVERT\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(\s*(\d+)\s*\))?$", re.IGNORECASE)
_SIGNAL_RE = re.compile(r"^SIGNAL\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(\s*(\d+)\s*\))?$", re.IGNORECASE)
_GOTO_RE = re.compile(r"^GOTO\s+([A-Za-z_][A-Za-z0-9_]*)$", re.IGNORECASE)
_OPEN_RE = re.compile(
    r"^OPEN\s+FILE\s*\(\s*([A-Za-z0-9_.:-]+)\s*\)\s+ENVIRONMENT\s*\(\s*(LOCKED|SHARED|READONLY)\s*\)$",
    re.IGNORECASE,
)
_CLOSE_RE = re.compile(r"^CLOSE\s+FILE\s*\(\s*([A-Za-z0-9_.:-]+)\s*\)$", re.IGNORECASE)
_LOCK_RE = re.compile(r"^(LOCK|UNLOCK)\s*\(\s*([A-Za-z0-9_.:-]+)\s*,\s*(\d+)\s*\)$", re.IGNORECASE)
_OVERLAY_RE = re.compile(r"^OVERLAY\s*\(\s*([A-Za-z0-9_.:-]+)\s*\)$", re.IGNORECASE)
_PUT_RE = re.compile(r"^PUT\s+LIST\s*\(\s*(.+)\s*\)$", re.IGNORECASE)
_IF_RE = re.compile(r"^IF\s+(.+?)\s+THEN\s+(.+)$", re.IGNORECASE)
_LABEL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")


class Pl1SubsetGVm:
    """Deterministic interpreter for ANSI PL/I Subset G policy and lock scripts."""

    def __init__(
        self,
        *,
        pid: int = 1,
        lock_manager: RecordLockManager | None = None,
        overlay_manager: OverlayManager | None = None,
        max_steps: int = 512,
    ) -> None:
        self.pid = pid
        self.lock_manager = lock_manager or RecordLockManager()
        self.overlay_manager = overlay_manager
        self.max_steps = max_steps
        self.supervisor = ConditionSupervisor()
        self.vars: dict[str, FixedDecimal] = {}
        self.output: list[str] = []

    def _parse(self, source: str) -> tuple[list[_Statement], dict[str, int]]:
        # Strip /* ... */ comments
        cleaned = re.sub(r"/\*[\s\S]*?\*/", "", source)
        parts = [p.strip() for p in cleaned.split(";") if p.strip()]
        stmts: list[_Statement] = []
        labels: dict[str, int] = {}
        for part in parts:
            label: str | None = None
            body = part
            m_lbl = _LABEL_RE.match(body)
            if m_lbl and not body.upper().startswith(("ON ", "IF ")):
                label = m_lbl.group(1).upper()
                body = m_lbl.group(2).strip()
            idx = len(stmts)
            if label is not None:
                labels[label] = idx
            if body:
                stmts.append(_Statement(idx, label, body))
            elif label is not None:
                stmts.append(_Statement(idx, label, "NOP"))
        return stmts, labels

    def _eval_expr(self, expr: str) -> FixedDecimal:
        s = expr.strip()
        if s.upper() == "ONCODE()":
            return FixedDecimal.from_value(self.supervisor.oncode(), precision=10, scale=0)

        # Binary operators: +, -, *, /
        for op in ("+", "-", "*", "/"):
            # Split outside leading unary minus
            depth = 0
            for idx in range(len(s) - 1, 0, -1):
                ch = s[idx]
                if ch == ")":
                    depth += 1
                elif ch == "(":
                    depth -= 1
                elif depth == 0 and ch == op:
                    left = self._eval_expr(s[:idx])
                    right = self._eval_expr(s[idx + 1 :])
                    if op == "+":
                        return left + right
                    if op == "-":
                        return left - right
                    if op == "*":
                        return left * right
                    return left / right

        if s.startswith("(") and s.endswith(")"):
            return self._eval_expr(s[1:-1])
        key = s.upper()
        if key in self.vars:
            return self.vars[key]
        return FixedDecimal.from_value(s, precision=10, scale=2)

    def _eval_cond(self, expr: str) -> bool:
        for op in ("=", "!=", "<=", ">=", "<", ">"):
            if op in expr:
                lhs, rhs = expr.split(op, 1)
                a = self._eval_expr(lhs).value
                b = self._eval_expr(rhs).value
                if op == "=":
                    return a == b
                if op == "!=":
                    return a != b
                if op == "<=":
                    return a <= b
                if op == ">=":
                    return a >= b
                if op == "<":
                    return a < b
                return a > b
        return self._eval_expr(expr).value != Decimal(0)

    def _exec_single(self, text: str) -> None:
        stmt = text.strip()
        up = stmt.upper()
        if not stmt or up in ("NOP", "RETURN", "END"):
            return

        if m := _DECL_RE.match(stmt):
            name = m.group(1).upper()
            prec, scale = int(m.group(2)), int(m.group(3))
            init_raw = m.group(4)
            if init_raw is not None:
                val = self._eval_expr(init_raw)
                self.vars[name] = FixedDecimal.from_value(val.value, precision=prec, scale=scale)
            else:
                self.vars[name] = FixedDecimal.from_value("0", precision=prec, scale=scale)
            return

        if m := _ON_RE.match(stmt):
            cond = m.group(1).upper()
            sub = int(m.group(2)) if m.group(2) is not None else 0
            unit_stmt = m.group(3).strip()

            def _unit(_code: int, _detail: str, _body: str = unit_stmt) -> None:
                self._exec_single(_body)

            self.supervisor.register_on(cond, _unit, subcode=sub)
            return

        if m := _REVERT_RE.match(stmt):
            cond = m.group(1).upper()
            sub = int(m.group(2)) if m.group(2) is not None else 0
            self.supervisor.revert(cond, subcode=sub)
            return

        if m := _SIGNAL_RE.match(stmt):
            cond = m.group(1).upper()
            sub = int(m.group(2)) if m.group(2) is not None else 0
            self.supervisor.signal(cond, sub, detail="explicit SIGNAL")
            return

        if m := _GOTO_RE.match(stmt):
            raise Pl1GotoTransfer(m.group(1).upper())

        if m := _IF_RE.match(stmt):
            if self._eval_cond(m.group(1)):
                self._exec_single(m.group(2))
            return

        if m := _OPEN_RE.match(stmt):
            fid = m.group(1)
            mode = OpenMode[m.group(2).upper()]
            ok, err, msg = self.lock_manager.open_file(self.pid, fid, mode)
            if not ok:
                self.supervisor.signal(COND_LOCK_CONFLICT, err, detail=msg, file_name=fid)
            return

        if m := _CLOSE_RE.match(stmt):
            fid = m.group(1)
            ok, err, msg = self.lock_manager.close_file(self.pid, fid)
            if not ok:
                self.supervisor.signal(COND_ERROR, err, detail=msg, file_name=fid)
            return

        if m := _LOCK_RE.match(stmt):
            verb, fid, rec = m.group(1).upper(), m.group(2), int(m.group(3))
            if verb == "LOCK":
                ok, err, msg = self.lock_manager.lock_record(self.pid, fid, rec)
            else:
                ok, err, msg = self.lock_manager.unlock_record(self.pid, fid, rec)
            if not ok:
                if err == ERR_FILE_NOT_OPEN:
                    self.supervisor.signal(COND_ERROR, 15, detail=msg, file_name=fid)
                elif err == ERR_RECORD_LOCKED:
                    self.supervisor.signal(COND_LOCK_CONFLICT, err, detail=msg, file_name=fid)
                else:
                    self.supervisor.signal(COND_ERROR, err, detail=msg, file_name=fid)
            return

        if m := _OVERLAY_RE.match(stmt):
            ov_name = m.group(1)
            if self.overlay_manager is None:
                self.supervisor.signal(COND_ERROR, 8, detail=f"no overlay manager for {ov_name}")
                return
            try:
                res = self.overlay_manager.call_overlay(ov_name, {"pid": self.pid})
                self.output.append(f"OVERLAY:{ov_name}:{res.get('status', 'ok')}")
            except OverlayFault as exc:
                self.supervisor.signal(COND_ERROR, exc.code, detail=exc.detail)
            return

        if m := _PUT_RE.match(stmt):
            arg = m.group(1).strip()
            if (arg.startswith("'") and arg.endswith("'")) or (arg.startswith('"') and arg.endswith('"')):
                self.output.append(arg[1:-1])
            else:
                self.output.append(str(self._eval_expr(arg)))
            return

        if m := _ASSIGN_RE.match(stmt):
            name = m.group(1).upper()
            val = self._eval_expr(m.group(2))
            if name in self.vars:
                prev = self.vars[name]
                self.vars[name] = FixedDecimal.from_value(val.value, precision=prev.precision, scale=prev.scale)
            else:
                self.vars[name] = val
            return

        raise Pl1ConditionSignal(COND_ERROR, 1, f"unrecognized PL/I statement: {stmt}")

    def run(self, source: str) -> Pl1ExecutionReport:
        """Execute a PL/I Subset G script under ConditionSupervisor enforcement."""
        stmts, labels = self._parse(source)
        ip = 0
        steps = 0
        aborted = False
        abort_reason = ""

        while ip < len(stmts):
            if steps >= self.max_steps:
                aborted = True
                abort_reason = f"step budget exceeded ({self.max_steps})"
                break
            steps += 1
            stmt = stmts[ip]
            try:
                self._exec_single(stmt.raw)
                ip += 1
            except Pl1ConditionSignal as sig:
                try:
                    self.supervisor.signal(
                        sig.condition,
                        sig.subcode,
                        detail=sig.detail,
                        file_name=sig.file_name,
                    )
                    ip += 1
                except Pl1GotoTransfer as gt:
                    if gt.label not in labels:
                        aborted = True
                        abort_reason = f"unknown GOTO recovery label '{gt.label}'"
                        break
                    ip = labels[gt.label]
                except Pl1FatalAbort as fa:
                    aborted = True
                    abort_reason = str(fa)
                    break
            except Pl1GotoTransfer as gt:
                if gt.label not in labels:
                    aborted = True
                    abort_reason = f"unknown GOTO label '{gt.label}'"
                    break
                ip = labels[gt.label]
            except Pl1FatalAbort as fa:
                aborted = True
                abort_reason = str(fa)
                break

        return Pl1ExecutionReport(
            ok=(not aborted),
            aborted=aborted,
            abort_reason=abort_reason,
            steps_executed=steps,
            variables={k: str(v) for k, v in self.vars.items()},
            output=list(self.output),
            condition_events=[
                {
                    "condition": e.condition,
                    "subcode": e.subcode,
                    "handled": e.handled,
                    "recovered_via_goto": e.recovered_via_goto,
                    "aborted": e.aborted,
                    "detail": e.detail,
                }
                for e in self.supervisor.events
            ],
            last_oncode=self.supervisor.oncode(),
        )
