"""Explicit-reference index for a single, already authorized corpus.

Instances are not authorization boundaries and must not be shared between
principals. IDs are supplied and persisted by the calling storage layer.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import csv
import posixpath
from pathlib import PurePosixPath
import re
from urllib.parse import unquote, urlsplit

_LINK = re.compile(r"(?<!!)\[\[([^\]\n]{1,300})\]\]|(?<!!)\[[^\]\n]{1,300}\]\(([^\s)]+)\)")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _key(value: str) -> str:
    value = unquote(value).replace("\\", "/").strip().casefold()
    return value[:-3] if value.endswith(".md") else value


@dataclass(frozen=True, slots=True)
class Reference:
    target: str
    start: int
    end: int
    text: str


@dataclass(frozen=True, slots=True)
class KnowledgeUnit:
    id: str
    path: str
    text: str
    aliases: tuple[str, ...] = ()


def extract_references(text: str) -> tuple[Reference, ...]:
    """Extract supported links and character offsets, excluding code blocks."""
    result = []
    offset = 0
    fence = None
    for line in text.splitlines(keepends=True):
        marker = _FENCE.match(line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            offset += len(line)
            continue
        if fence is None and not line.startswith(("    ", "\t")):
            for match in _LINK.finditer(line):
                before = line[:match.start()]
                if (len(before) - len(before.rstrip("\\"))) % 2 or before.count("`") % 2:
                    continue
                raw = (match.group(1) or match.group(2)).split("|", 1)[0].strip()
                try:
                    parsed = urlsplit(raw)
                except ValueError:
                    continue
                if parsed.scheme or parsed.netloc or parsed.query or (not parsed.path and not parsed.fragment):
                    continue
                result.append(Reference(parsed.path, offset + match.start(), offset + match.end(), match.group()))
        offset += len(line)
    return tuple(result)


def extract_aliases(text: str) -> tuple[str, ...]:
    """Read simple YAML frontmatter aliases; unsupported YAML is ignored."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ()
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return ()
    aliases: list[str] = []
    for i in range(1, end):
        match = re.fullmatch(r"aliases\s*:\s*(.*?)\s*", lines[i], re.IGNORECASE)
        if not match:
            continue
        value = match.group(1)
        if value.startswith("[") and value.endswith("]"):
            try:
                aliases.extend(next(csv.reader([value[1:-1]], skipinitialspace=True)))
            except csv.Error:
                return ()
        elif value:
            aliases.append(value)
        else:
            for line in lines[i + 1:end]:
                item = re.fullmatch(r"\s+-\s+(.+?)\s*", line)
                if not item:
                    break
                aliases.append(item.group(1))
        break
    return tuple(a for value in aliases if (a := value.strip().strip("\"'").strip()) and len(a) <= 300)


class ReferenceIndex:
    """Index explicit links, retaining ambiguous and absent targets separately."""

    def __init__(self) -> None:
        self.units: dict[str, KnowledgeUnit] = {}
        self.references: dict[str, tuple[Reference, ...]] = {}
        self._names: dict[str, set[str]] = defaultdict(set)
        self._referrers: dict[str, set[str]] = defaultdict(set)
        self.resolved_links: dict[str, Counter[str]] = {}
        self.unresolved_links: dict[str, Counter[str]] = {}
        self.backlinks: dict[str, Counter[str]] = defaultdict(Counter)

    @staticmethod
    def _unit_keys(unit: KnowledgeUnit) -> set[str]:
        path = _key(posixpath.normpath(unit.path.replace("\\", "/")))
        return {key for key in (path, PurePosixPath(path).name, *(_key(a) for a in unit.aliases)) if key}

    @staticmethod
    def _lookup_keys(unit: KnowledgeUnit, target: str) -> tuple[str, ...]:
        target = unquote(target).replace("\\", "/").strip()
        if target.startswith(("./", "../")):
            path = posixpath.normpath(posixpath.join(posixpath.dirname(unit.path.replace("\\", "/")), target))
            if path == ".." or path.startswith("../") or path.startswith("/"):
                return ()
            return (_key(path),)
        return (_key(posixpath.normpath(target)),) if target else ()

    def _resolve_source(self, source: str) -> None:
        for target in self.resolved_links.get(source, {}):
            self.backlinks[target].pop(source, None)
            if not self.backlinks[target]:
                del self.backlinks[target]
        resolved: Counter[str] = Counter()
        unresolved: Counter[str] = Counter()
        for ref in self.references[source]:
            target = self.resolve(ref.target, source_id=source)
            if target is not None:
                resolved[target] += 1
            else:
                unresolved[ref.target] += 1
        self.resolved_links[source] = resolved
        self.unresolved_links[source] = unresolved
        for target, count in resolved.items():
            self.backlinks[target][source] = count

    def resolve(self, target: str, *, source_id: str | None = None) -> str | None:
        """Resolve an unambiguous target within this pre-authorized index."""
        if not target and source_id is not None:
            return source_id
        keys = self._lookup_keys(self.units[source_id], target) if source_id is not None else (_key(target),)
        matches = self._names.get(keys[0], set()) if keys else set()
        return next(iter(matches)) if len(matches) == 1 else None

    def pending_key(self, source_id: str, target: str) -> str:
        """Identify a pending target without merging distinct relative paths."""
        keys = self._lookup_keys(self.units[source_id], target)
        return keys[0] if keys else f"invalid:{source_id}:{target}"

    def upsert(self, unit: KnowledgeUnit) -> None:
        if not unit.id or not unit.path or not isinstance(unit.text, str):
            raise ValueError("unit id, path and text are required")
        old = self.units.get(unit.id)
        old_keys = self._unit_keys(old) if old else set()
        new_keys = self._unit_keys(unit)
        affected = {unit.id}
        for key in old_keys | new_keys:
            affected.update(self._referrers.get(key, ()))
        if old:
            for key in old_keys:
                self._names[key].discard(unit.id)
                if not self._names[key]:
                    del self._names[key]
            for key in {key for ref in self.references[unit.id] for key in self._lookup_keys(old, ref.target)}:
                self._referrers[key].discard(unit.id)
                if not self._referrers[key]:
                    del self._referrers[key]
        self.units[unit.id] = unit
        self.references[unit.id] = extract_references(unit.text)
        for key in new_keys:
            self._names[key].add(unit.id)
        for ref in self.references[unit.id]:
            for key in self._lookup_keys(unit, ref.target):
                self._referrers[key].add(unit.id)
        for source in affected:
            self._resolve_source(source)

    def remove(self, unit_id: str) -> None:
        unit = self.units[unit_id]
        affected: set[str] = set()
        for key in self._unit_keys(unit):
            affected.update(self._referrers.get(key, ()))
            self._names[key].discard(unit_id)
            if not self._names[key]:
                del self._names[key]
        for key in {key for ref in self.references.pop(unit_id) for key in self._lookup_keys(unit, ref.target)}:
            self._referrers[key].discard(unit_id)
            if not self._referrers[key]:
                del self._referrers[key]
        for target in self.resolved_links.pop(unit_id, {}):
            self.backlinks[target].pop(unit_id, None)
            if not self.backlinks[target]:
                del self.backlinks[target]
        self.unresolved_links.pop(unit_id, None)
        del self.units[unit_id]
        for source in affected - {unit_id}:
            self._resolve_source(source)

    def local_ids(self, root: str, depth: int, *, max_nodes: int = 10000) -> tuple[set[str], bool]:
        if root not in self.units or type(depth) is not int or depth < 0 or type(max_nodes) is not int or max_nodes < 1:
            raise ValueError("invalid local graph request")
        visited = {root}
        queue = deque([(root, 0)])
        while queue:
            node, level = queue.popleft()
            if level == depth:
                continue
            neighbors = self.resolved_links[node].keys() | self.backlinks.get(node, {}).keys()
            for neighbor in sorted(neighbors):
                if neighbor not in visited:
                    if len(visited) >= max_nodes:
                        return visited, True
                    visited.add(neighbor)
                    queue.append((neighbor, level + 1))
        return visited, False
