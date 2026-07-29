"""Verified, portable backups for Lumina-owned state."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .config import Settings
from .utils import canonical_json, new_id, utc_now


BACKUP_FORMAT = "lumina-backup-v1"


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BackupResult:
    path: str
    created_at: str
    database_sha256: str
    canon_sha256: str
    bytes: int


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_integrity(path: Path) -> str:
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        row = connection.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error as exc:
        raise BackupError("backup database failed to open") from exc
    finally:
        if "connection" in locals():
            connection.close()
    result = str(row[0]) if row else "missing result"
    if result.lower() != "ok":
        raise BackupError(f"database integrity check failed: {result}")
    return result


def create_backup(settings: Settings, destination: Path | None = None) -> BackupResult:
    """Create an online SQLite snapshot and a hash-verified archive."""

    settings.prepare()
    if not settings.database_path.exists():
        raise BackupError("Lumina database does not exist yet")
    created_at = utc_now()
    safe_stamp = created_at.replace(":", "").replace("-", "")
    output = (
        destination.expanduser().resolve()
        if destination
        else (
            settings.home
            / "exports"
            / f"lumina-{safe_stamp}-{new_id('bk').split('_', 1)[1][:8]}.luminabackup"
        )
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise BackupError(f"backup already exists: {output}")

    staging = Path(tempfile.mkdtemp(prefix="lumina-backup-", dir=settings.home))
    try:
        database_copy = staging / "new-light-nexus.db"
        source = sqlite3.connect(settings.database_path)
        target = sqlite3.connect(database_copy)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        _sqlite_integrity(database_copy)

        canon_copy = staging / "lumina-canon.json"
        shutil.copy2(settings.canon_path, canon_copy)
        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": created_at,
            "files": {
                database_copy.name: {
                    "sha256": _sha256(database_copy),
                    "bytes": database_copy.stat().st_size,
                },
                canon_copy.name: {
                    "sha256": _sha256(canon_copy),
                    "bytes": canon_copy.stat().st_size,
                },
            },
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{output.name}.",
            dir=output.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            with zipfile.ZipFile(
                temporary,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            ) as archive:
                for name in ("manifest.json", database_copy.name, canon_copy.name):
                    archive.write(staging / name, arcname=name)
            os.replace(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    return BackupResult(
        path=str(output),
        created_at=created_at,
        database_sha256=manifest["files"]["new-light-nexus.db"]["sha256"],
        canon_sha256=manifest["files"]["lumina-canon.json"]["sha256"],
        bytes=output.stat().st_size,
    )


def inspect_backup(archive_path: Path) -> dict[str, Any]:
    """Validate archive names, hashes, manifest, and SQLite integrity."""

    archive_path = archive_path.expanduser().resolve()
    if not archive_path.is_file():
        raise BackupError(f"backup not found: {archive_path}")
    staging = Path(tempfile.mkdtemp(prefix="lumina-inspect-"))
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            names = set(archive.namelist())
            expected = {"manifest.json", "new-light-nexus.db", "lumina-canon.json"}
            if names != expected:
                raise BackupError("backup contains unexpected or missing files")
            total_size = sum(info.file_size for info in archive.infolist())
            if total_size > 8_000_000_000:
                raise BackupError("backup expands beyond the eight-gigabyte limit")
            for info in archive.infolist():
                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts:
                    raise BackupError("backup contains an unsafe path")
                if info.file_size > 8_000_000_000:
                    raise BackupError("backup member exceeds the size limit")
                if (
                    info.compress_size > 0
                    and info.file_size / info.compress_size > 5000
                ):
                    raise BackupError("backup member has an unsafe compression ratio")
            archive.extractall(staging)
        try:
            manifest = json.loads((staging / "manifest.json").read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackupError("backup manifest is invalid") from exc
        if manifest.get("format") != BACKUP_FORMAT:
            raise BackupError("unsupported backup format")
        for name in ("new-light-nexus.db", "lumina-canon.json"):
            record = manifest.get("files", {}).get(name)
            if not isinstance(record, dict):
                raise BackupError(f"manifest record missing: {name}")
            file_path = staging / name
            if _sha256(file_path) != record.get("sha256"):
                raise BackupError(f"hash mismatch: {name}")
            if file_path.stat().st_size != record.get("bytes"):
                raise BackupError(f"size mismatch: {name}")
        _sqlite_integrity(staging / "new-light-nexus.db")
        try:
            json.loads((staging / "lumina-canon.json").read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackupError("canon JSON is invalid") from exc
        return manifest
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def restore_backup(
    settings: Settings,
    archive_path: Path,
    *,
    safety_copy: bool = True,
) -> dict[str, Any]:
    """Restore state atomically after validation, preserving the prior database."""

    manifest = inspect_backup(archive_path)
    settings.prepare()
    staging = Path(tempfile.mkdtemp(prefix="lumina-restore-", dir=settings.home))
    previous: BackupResult | None = None
    try:
        with zipfile.ZipFile(archive_path.expanduser().resolve(), "r") as archive:
            archive.extract("new-light-nexus.db", staging)
        if settings.database_path.exists() and safety_copy:
            previous = create_backup(settings)
        replacement = staging / "new-light-nexus.db"
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{settings.database_path.name}.restore-",
            dir=settings.database_path.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            shutil.copy2(replacement, temporary)
            _sqlite_integrity(temporary)
            os.replace(temporary, settings.database_path)
        finally:
            temporary.unlink(missing_ok=True)
        for suffix in ("-wal", "-shm"):
            Path(str(settings.database_path) + suffix).unlink(missing_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {
        "restored_from": str(archive_path.expanduser().resolve()),
        "created_at": manifest["created_at"],
        "database_sha256": manifest["files"]["new-light-nexus.db"]["sha256"],
        "safety_copy": asdict(previous) if previous else None,
    }


def export_workspace_json(runtime: Any, destination: Path) -> dict[str, Any]:
    """Export user-readable state without secrets or binary embeddings."""

    output = destination.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    sessions = runtime.database.list_sessions(runtime.workspace_id, limit=500)
    memories = runtime.database.list_memory_rows(
        runtime.workspace_id,
        states=("accepted", "candidate", "rejected", "superseded"),
        limit=10000,
    )
    for memory in memories:
        memory.pop("embedding", None)
        memory.pop("embedding_json", None)
    payload = {
        "format": "lumina-readable-export-v3",
        "exported_at": utc_now(),
        "workspace_id": runtime.workspace_id,
        "status": runtime.status(),
        "sessions": [
            {**session, "turns": runtime.database.list_turns(session["id"], 2000)}
            for session in sessions
        ],
        "memories": memories,
        "profile": runtime.database.list_profile_facts(runtime.workspace_id),
        "curiosity": runtime.database.list_curiosity_items(
            runtime.workspace_id,
            statuses=("open", "researching", "answered", "archived"),
            limit=1000,
        ),
        "emotion_signals": runtime.database.list_emotion_signals(
            runtime.workspace_id,
            limit=1000,
        ),
        "consent_records": runtime.database.list_consent_records(
            runtime.workspace_id,
            limit=1000,
        ),
        "care_records": runtime.database.list_care_records(
            runtime.workspace_id,
            review_states=("candidate", "accepted", "rejected"),
            limit=1000,
        ),
        "goals": [
            runtime.planning.as_dict(goal)
            for goal in runtime.planning.list_goals(
                runtime.workspace_id,
                limit=500,
            )
        ],
        "guardian_checkpoints": runtime.guardian.list_checkpoints(
            runtime.workspace_id,
            "project-lumina",
            limit=1000,
        ),
        "events": runtime.database.list_events(runtime.workspace_id, limit=5000),
        "audit": runtime.audit.list_events(limit=5000),
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output.name}.",
        dir=output.parent,
        text=True,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, output)
    finally:
        Path(temporary_name).unlink(missing_ok=True)
    return {"path": str(output), "bytes": output.stat().st_size, "sha256": _sha256(output)}
