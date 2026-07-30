"""Human-readable, content-addressed Markdown storage for New Light Nexus.

The vault is intentionally boring. Markdown is the inspectable source material,
while SQLite stores provenance, review state, retrieval vectors, and locators.
Imported text never enters recall merely because it exists in the vault.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


MAX_DOCUMENT_BYTES = 5_000_000
DEFAULT_FRAGMENT_CHARS = 1_800
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_SAFE_COMPONENT = re.compile(r"[^a-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class VaultDocument:
    relative_path: str
    sha256: str
    bytes: int


@dataclass(frozen=True, slots=True)
class MarkdownFragment:
    index: int
    title: str
    content: str
    content_sha256: str
    locator: dict[str, Any]


def canonical_markdown(content: str) -> str:
    """Normalize line endings and one trailing newline without rewriting text."""

    if "\x00" in content:
        raise ValueError("Markdown cannot contain NUL bytes")
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise ValueError("Markdown document cannot be empty")
    normalized = normalized.rstrip("\n") + "\n"
    size = len(normalized.encode("utf-8"))
    if size > MAX_DOCUMENT_BYTES:
        raise ValueError(
            f"Markdown document exceeds the {MAX_DOCUMENT_BYTES}-byte limit"
        )
    return normalized


def _slug(value: str, *, fallback: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    safe = _SAFE_COMPONENT.sub("-", ascii_value).strip("-._")
    return (safe or fallback)[:72]


def _paragraph_units(content: str) -> list[tuple[str, int, int, str | None]]:
    """Return paragraph-like units with exact one-based line spans."""

    lines = content.rstrip("\n").split("\n")
    units: list[tuple[str, int, int, str | None]] = []
    buffered: list[str] = []
    start_line = 1
    heading: str | None = None

    def flush(end_line: int) -> None:
        nonlocal buffered, start_line
        text = "\n".join(buffered).strip()
        if text:
            units.append((text, start_line, end_line, heading))
        buffered = []

    for number, line in enumerate(lines, start=1):
        match = _HEADING.match(line)
        if match:
            flush(number - 1)
            heading = match.group(2).strip()
            units.append((line.strip(), number, number, heading))
            start_line = number + 1
            continue
        if not line.strip():
            flush(number - 1)
            start_line = number + 1
            continue
        if not buffered:
            start_line = number
        buffered.append(line)
    flush(len(lines))
    return units


def split_markdown(
    title: str,
    content: str,
    *,
    max_chars: int = DEFAULT_FRAGMENT_CHARS,
) -> list[MarkdownFragment]:
    """Create deterministic, source-located fragments without model inference."""

    document = canonical_markdown(content)
    clean_title = " ".join(title.split())
    if not clean_title:
        raise ValueError("document title cannot be empty")
    if max_chars < 256 or max_chars > 20_000:
        raise ValueError("fragment size must be between 256 and 20000 characters")

    expanded: list[tuple[str, int, int, str | None]] = []
    for text, start_line, end_line, heading in _paragraph_units(document):
        if len(text) <= max_chars:
            expanded.append((text, start_line, end_line, heading))
            continue
        for offset in range(0, len(text), max_chars):
            expanded.append(
                (
                    text[offset : offset + max_chars],
                    start_line,
                    end_line,
                    heading,
                )
            )

    packed: list[tuple[str, int, int, str | None]] = []
    buffer: list[str] = []
    buffer_start = 1
    buffer_end = 1
    buffer_heading: str | None = None
    for text, start_line, end_line, heading in expanded:
        proposed = "\n\n".join((*buffer, text))
        heading_changed = bool(buffer and heading != buffer_heading and heading)
        if buffer and (len(proposed) > max_chars or heading_changed):
            packed.append(
                (
                    "\n\n".join(buffer),
                    buffer_start,
                    buffer_end,
                    buffer_heading,
                )
            )
            buffer = []
        if not buffer:
            buffer_start = start_line
            buffer_heading = heading
        buffer.append(text)
        buffer_end = end_line
    if buffer:
        packed.append(
            (
                "\n\n".join(buffer),
                buffer_start,
                buffer_end,
                buffer_heading,
            )
        )

    heading_counts: dict[str, int] = {}
    fragments: list[MarkdownFragment] = []
    for index, (text, start_line, end_line, heading) in enumerate(packed):
        label = heading or f"Part {index + 1}"
        heading_counts[label] = heading_counts.get(label, 0) + 1
        occurrence = heading_counts[label]
        fragment_title = f"{clean_title} — {label}"
        if occurrence > 1:
            fragment_title += f" ({occurrence})"
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        fragments.append(
            MarkdownFragment(
                index=index,
                title=fragment_title,
                content=text,
                content_sha256=digest,
                locator={
                    "fragment_index": index,
                    "heading": heading,
                    "start_line": start_line,
                    "end_line": end_line,
                },
            )
        )
    if not fragments:
        raise RuntimeError("Markdown produced no indexable fragments")
    return fragments


class MemoryVault:
    """Atomic Markdown storage rooted beneath Lumina's private state directory."""

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()

    def prepare(self) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            self.root.chmod(0o700)
        except OSError:
            pass

    def store(
        self,
        *,
        workspace_id: str,
        title: str,
        content: str,
    ) -> VaultDocument:
        canonical = canonical_markdown(content)
        payload = canonical.encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()
        workspace = _slug(workspace_id, fallback="workspace")
        filename = f"{_slug(title, fallback='memory')}--{digest[:16]}.md"
        relative = PurePosixPath(workspace, digest[:2], filename)
        target = self._resolve(relative.as_posix())
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            target.parent.chmod(0o700)
        except OSError:
            pass

        if target.exists() or target.is_symlink():
            if target.is_symlink() or not target.is_file():
                raise RuntimeError("vault target is not a regular file")
            existing = target.read_bytes()
            if existing != payload:
                raise RuntimeError("content-addressed vault collision")
            return VaultDocument(relative.as_posix(), digest, len(payload))

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{filename}.",
            dir=target.parent,
        )
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, target)
        finally:
            Path(temporary_name).unlink(missing_ok=True)
        return VaultDocument(relative.as_posix(), digest, len(payload))

    def read(self, relative_path: str) -> str:
        target = self._resolve(relative_path)
        if target.is_symlink() or not target.is_file():
            raise FileNotFoundError("vault document is missing or unsafe")
        data = target.read_bytes()
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError("vault document exceeds the read limit")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("vault document is not UTF-8") from exc

    def verify(
        self,
        *,
        relative_path: str,
        expected_sha256: str,
        expected_bytes: int,
    ) -> dict[str, Any]:
        try:
            target = self._resolve(relative_path)
        except ValueError:
            return {"status": "unsafe_path", "valid": False}
        if target.is_symlink():
            return {"status": "unsafe_symlink", "valid": False}
        if not target.is_file():
            return {"status": "missing", "valid": False}
        data = target.read_bytes()
        actual_hash = hashlib.sha256(data).hexdigest()
        actual_bytes = len(data)
        valid = actual_hash == expected_sha256 and actual_bytes == expected_bytes
        return {
            "status": "verified" if valid else "tampered",
            "valid": valid,
            "actual_sha256": actual_hash,
            "actual_bytes": actual_bytes,
        }

    def iter_files(self) -> Iterable[tuple[str, Path]]:
        self.prepare()
        for path in sorted(self.root.rglob("*")):
            if path.is_symlink():
                raise RuntimeError("memory vault contains a symlink")
            if path.is_file():
                if path.suffix.lower() != ".md":
                    raise RuntimeError("memory vault contains a non-Markdown file")
                relative = path.relative_to(self.root).as_posix()
                yield relative, path

    def _resolve(self, relative_path: str) -> Path:
        relative = PurePosixPath(relative_path)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ValueError("unsafe vault path")
        self.prepare()
        target = (self.root / Path(*relative.parts)).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("vault path escaped its root") from exc
        return target
