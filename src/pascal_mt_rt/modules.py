"""Pascal/MT+ Separate Compilation Modules (MODULE / EXTERNAL / MODEND) & Table 2-2 Options.

Primary-source grounding:
  - Pascal_MT+_Language_Reference_Manual_Feb83.pdf (Sec 1.4 Modules)
  - Pascal_MT+_Language_CPM_Programmers_Guide_Mar83.pdf (Table 2-2 Compiler Options,
    Sec 3.1 Modules, 7-significant-char external linkage rule)
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CompilerOptions:
    """Pascal/MT+ Table 2-2 compiler safety options (fail-closed defaults)."""

    range_check: bool = True       # $R+ (monitors array subscripts and subrange assignments)
    strict_type: bool = True       # $T+ (enforces strict type compatibility)
    exception_check: bool = True   # $X+ (enables divide-by-zero / overflow checks)
    recursive_vars: bool = True    # $S+ (stack-allocated locals vs static)
    entry_points: bool = True      # $E+ (emits linkable entry symbols)
    rom_split: bool = True         # Separate immutable ROM code from mutable RAM data


@dataclass(frozen=True)
class ModuleSpec:
    """Separately compiled Pascal/MT+ MODULE unit."""

    name: str
    exports: tuple[str, ...]
    externals: tuple[str, ...] = ()
    rom_code_bytes: int = 1024
    ram_data_bytes: int = 256
    options: CompilerOptions = field(default_factory=CompilerOptions)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("module name cannot be empty")
        if self.rom_code_bytes < 0 or self.ram_data_bytes < 0:
            raise ValueError("module byte budgets must be nonnegative")


class ModuleLinker:
    """Clean-room LINK/MT+ static symbol resolver & dependency verifier."""

    MAX_SIGNIFICANT_EXTERNAL_CHARS = 7

    def __init__(self) -> None:
        self._modules: dict[str, ModuleSpec] = {}
        self._symbol_table: dict[str, str] = {}   # 7-char canonical symbol -> module name

    @classmethod
    def canonical_symbol(cls, sym: str) -> str:
        clean = sym.strip().upper()
        if not clean:
            raise ValueError("external symbol cannot be empty")
        return clean[: cls.MAX_SIGNIFICANT_EXTERNAL_CHARS]

    def register_module(self, spec: ModuleSpec) -> None:
        if spec.name in self._modules:
            raise ValueError(f"duplicate module: {spec.name}")
        staged: dict[str, str] = {}
        for exp in spec.exports:
            canon = self.canonical_symbol(exp)
            if canon in self._symbol_table or canon in staged:
                owner = self._symbol_table.get(canon, spec.name)
                raise ValueError(
                    f"7-char external symbol collision '{canon}' between '{owner}' and '{spec.name}'"
                )
            staged[canon] = spec.name
        self._modules[spec.name] = spec
        self._symbol_table.update(staged)

    def link(self) -> dict[str, object]:
        """Resolve every EXTERNAL symbol and detect unresolved refs or circular deps."""
        unresolved: list[tuple[str, str]] = []
        edges: dict[str, set[str]] = {m: set() for m in self._modules}

        for mod_name, spec in self._modules.items():
            for ext in spec.externals:
                canon = self.canonical_symbol(ext)
                provider = self._symbol_table.get(canon)
                if provider is None:
                    unresolved.append((mod_name, ext))
                elif provider != mod_name:
                    edges[mod_name].add(provider)

        # Cycle check via DFS
        visiting: set[str] = set()
        visited: set[str] = set()
        cycles: list[str] = []

        def _dfs(node: str) -> None:
            visiting.add(node)
            for nxt in sorted(edges[node]):
                if nxt in visiting:
                    cycles.append(f"{node}->{nxt}")
                elif nxt not in visited:
                    _dfs(nxt)
            visiting.remove(node)
            visited.add(node)

        for mod_name in sorted(self._modules):
            if mod_name not in visited:
                _dfs(mod_name)

        total_rom = sum(m.rom_code_bytes for m in self._modules.values())
        total_ram = sum(m.ram_data_bytes for m in self._modules.values())
        return {
            "ok": (len(unresolved) == 0 and len(cycles) == 0),
            "module_count": len(self._modules),
            "symbol_count": len(self._symbol_table),
            "unresolved": unresolved,
            "cycles": cycles,
            "total_rom_bytes": total_rom,
            "total_ram_bytes": total_ram,
        }
