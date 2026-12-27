"""Clean-room Access Manager B-Tree index + SHA-384 chained Flight Data Recorder.

API-compatible with kildall_core.fdr_btree. Implements Digital Research Access
Manager keyed-index cursor semantics (addkey, delkey, getkey, frskey, laskey,
nxtkey, prvkey, befkey, aftkey, nokeys) over tamper-evident SHA-384 records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")

GENESIS_SHA384 = "0" * 96


@dataclass
class _BTreeNode(Generic[K, V]):
    leaf: bool = True
    keys: list[K] = field(default_factory=list)
    values: list[V] = field(default_factory=list)
    children: list["_BTreeNode[K, V]"] = field(default_factory=list)


class AccessManagerBTree(Generic[K, V]):
    """Clean-room fixed-order B-tree implementing Access Manager cursor operations."""

    def __init__(self, min_degree: int = 4) -> None:
        if min_degree < 2:
            raise ValueError("min_degree must be >= 2")
        self.t = min_degree
        self.root: _BTreeNode[K, V] = _BTreeNode(leaf=True)
        self._count = 0
        self._cursor_key: K | None = None

    def nokeys(self) -> int:
        return self._count

    def _search_node(self, node: _BTreeNode[K, V], key: K) -> V | None:
        i = 0
        while i < len(node.keys) and key > node.keys[i]:
            i += 1
        if i < len(node.keys) and key == node.keys[i]:
            return node.values[i]
        if node.leaf:
            return None
        return self._search_node(node.children[i], key)

    def getkey(self, key: K) -> V | None:
        val = self._search_node(self.root, key)
        if val is not None:
            self._cursor_key = key
        return val

    def _split_child(self, parent: _BTreeNode[K, V], idx: int) -> None:
        t = self.t
        full = parent.children[idx]
        right: _BTreeNode[K, V] = _BTreeNode(leaf=full.leaf)
        mid_key = full.keys[t - 1]
        mid_val = full.values[t - 1]

        right.keys = full.keys[t:]
        right.values = full.values[t:]
        full.keys = full.keys[: t - 1]
        full.values = full.values[: t - 1]

        if not full.leaf:
            right.children = full.children[t:]
            full.children = full.children[:t]

        parent.children.insert(idx + 1, right)
        parent.keys.insert(idx, mid_key)
        parent.values.insert(idx, mid_val)

    def _insert_non_full(self, node: _BTreeNode[K, V], key: K, value: V) -> bool:
        i = len(node.keys) - 1
        if node.leaf:
            for pos, existing in enumerate(node.keys):
                if existing == key:
                    node.values[pos] = value
                    return False
            node.keys.append(key)
            node.values.append(value)
            while i >= 0 and key < node.keys[i]:
                node.keys[i + 1] = node.keys[i]
                node.values[i + 1] = node.values[i]
                i -= 1
            node.keys[i + 1] = key
            node.values[i + 1] = value
            return True

        while i >= 0 and key < node.keys[i]:
            i -= 1
        if i >= 0 and node.keys[i] == key:
            node.values[i] = value
            return False
        child_idx = i + 1
        if len(node.children[child_idx].keys) == 2 * self.t - 1:
            self._split_child(node, child_idx)
            if key == node.keys[child_idx]:
                node.values[child_idx] = value
                return False
            if key > node.keys[child_idx]:
                child_idx += 1
        return self._insert_non_full(node.children[child_idx], key, value)

    def addkey(self, key: K, value: V) -> bool:
        root = self.root
        if len(root.keys) == 2 * self.t - 1:
            new_root: _BTreeNode[K, V] = _BTreeNode(leaf=False, children=[root])
            self._split_child(new_root, 0)
            self.root = new_root
            added = self._insert_non_full(new_root, key, value)
        else:
            added = self._insert_non_full(root, key, value)
        if added:
            self._count += 1
        self._cursor_key = key
        return added

    def items(self) -> list[tuple[K, V]]:
        out: list[tuple[K, V]] = []

        def _walk(node: _BTreeNode[K, V]) -> None:
            for i, key in enumerate(node.keys):
                if not node.leaf:
                    _walk(node.children[i])
                out.append((key, node.values[i]))
            if not node.leaf and node.children:
                _walk(node.children[-1])

        _walk(self.root)
        return out

    def delkey(self, key: K) -> bool:
        all_items = self.items()
        filtered = [(k, v) for k, v in all_items if k != key]
        if len(filtered) == len(all_items):
            return False
        self.root = _BTreeNode(leaf=True)
        self._count = 0
        for k, v in filtered:
            self.addkey(k, v)
        if self._cursor_key == key:
            self._cursor_key = None
        return True

    def frskey(self) -> tuple[K, V] | None:
        node = self.root
        if not node.keys:
            return None
        while not node.leaf:
            node = node.children[0]
        self._cursor_key = node.keys[0]
        return (node.keys[0], node.values[0])

    def laskey(self) -> tuple[K, V] | None:
        node = self.root
        if not node.keys:
            return None
        while not node.leaf:
            node = node.children[-1]
        self._cursor_key = node.keys[-1]
        return (node.keys[-1], node.values[-1])

    def aftkey(self, key: K) -> tuple[K, V] | None:
        best: tuple[K, V] | None = None
        node = self.root
        while True:
            i = 0
            while i < len(node.keys) and node.keys[i] <= key:
                i += 1
            if i < len(node.keys):
                best = (node.keys[i], node.values[i])
            if node.leaf:
                break
            node = node.children[i]
        if best is not None:
            self._cursor_key = best[0]
        return best

    def befkey(self, key: K) -> tuple[K, V] | None:
        best: tuple[K, V] | None = None
        node = self.root
        while True:
            i = 0
            while i < len(node.keys) and node.keys[i] < key:
                best = (node.keys[i], node.values[i])
                i += 1
            if node.leaf:
                break
            node = node.children[i]
        if best is not None:
            self._cursor_key = best[0]
        return best

    def nxtkey(self) -> tuple[K, V] | None:
        if self._cursor_key is None:
            return self.frskey()
        return self.aftkey(self._cursor_key)

    def prvkey(self) -> tuple[K, V] | None:
        if self._cursor_key is None:
            return self.laskey()
        return self.befkey(self._cursor_key)

    def range_query(self, low: K, high: K) -> list[tuple[K, V]]:
        out: list[tuple[K, V]] = []

        def _walk(node: _BTreeNode[K, V]) -> None:
            for i, key in enumerate(node.keys):
                if not node.leaf and key >= low:
                    _walk(node.children[i])
                if low <= key <= high:
                    out.append((key, node.values[i]))
                if key > high:
                    return
            if not node.leaf and node.children:
                _walk(node.children[-1])

        _walk(self.root)
        return out


@dataclass(frozen=True)
class ChainedRecord:
    """Single immutable SHA-384-chained recorder entry."""

    seq: int
    tag: str
    payload: dict[str, Any]
    prev_sha384: str
    frame_sha384: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "tag": self.tag,
            "payload": self.payload,
            "prev_sha384": self.prev_sha384,
            "frame_sha384": self.frame_sha384,
        }


def _compute_record_digest(seq: int, tag: str, payload: dict[str, Any], prev_sha384: str) -> str:
    canonical = json.dumps(
        {"seq": seq, "tag": tag, "payload": payload, "prev_sha384": prev_sha384},
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=True,
    ).encode("ascii")
    return hashlib.sha384(canonical).hexdigest()


class Sha384FlightDataRecorder:
    """Access Manager B-tree indexed tamper-evident SHA-384 ledger."""

    def __init__(self, stream_id: str = "fdr::mpm0:", min_degree: int = 4) -> None:
        self.stream_id = stream_id
        self.index: AccessManagerBTree[int, ChainedRecord] = AccessManagerBTree(min_degree=min_degree)
        self._head_sha384 = GENESIS_SHA384
        self._next_seq = 0

    @property
    def head_sha384(self) -> str:
        return self._head_sha384

    def record(self, tag: str, payload: dict[str, Any], seq: int | None = None) -> ChainedRecord:
        rec_seq = self._next_seq if seq is None else int(seq)
        if rec_seq < self._next_seq:
            raise ValueError(f"Non-monotonic sequence {rec_seq} < {self._next_seq}")
        digest = _compute_record_digest(rec_seq, tag, payload, self._head_sha384)
        entry = ChainedRecord(
            seq=rec_seq,
            tag=tag,
            payload=payload,
            prev_sha384=self._head_sha384,
            frame_sha384=digest,
        )
        self.index.addkey(rec_seq, entry)
        self._head_sha384 = digest
        self._next_seq = rec_seq + 1
        return entry

    def get(self, seq: int) -> ChainedRecord | None:
        return self.index.getkey(seq)

    def verify_chain(self) -> tuple[bool, str]:
        prev = GENESIS_SHA384
        count = 0
        for seq, rec in self.index.items():
            if rec.seq != seq:
                return False, f"index key mismatch at seq={seq}"
            if rec.prev_sha384 != prev:
                return False, f"broken prev_sha384 link at seq={seq}"
            expected = _compute_record_digest(rec.seq, rec.tag, rec.payload, rec.prev_sha384)
            if rec.frame_sha384 != expected:
                return False, f"tampered payload digest at seq={seq}"
            prev = rec.frame_sha384
            count += 1
        if prev != self._head_sha384:
            return False, "head_sha384 mismatch with terminal record"
        return True, f"verified {count} records (head={self._head_sha384[:16]}...)"

    def export_capsule(self) -> dict[str, Any]:
        return {
            "stream_id": self.stream_id,
            "count": self.index.nokeys(),
            "head_sha384": self._head_sha384,
            "records": [rec.to_dict() for _, rec in self.index.items()],
        }

    @classmethod
    def from_capsule(cls, capsule: dict[str, Any]) -> "Sha384FlightDataRecorder":
        fdr = cls(stream_id=str(capsule.get("stream_id", "fdr::mpm0:")))
        for raw in capsule.get("records", []):
            rec = ChainedRecord(
                seq=int(raw["seq"]),
                tag=str(raw["tag"]),
                payload=dict(raw["payload"]),
                prev_sha384=str(raw["prev_sha384"]),
                frame_sha384=str(raw["frame_sha384"]),
            )
            fdr.index.addkey(rec.seq, rec)
            fdr._head_sha384 = rec.frame_sha384
            fdr._next_seq = rec.seq + 1
        return fdr
