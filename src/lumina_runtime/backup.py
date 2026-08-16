"""Verified, portable backups for Lumina-owned state."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import crypto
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
    encrypted: bool = False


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


def create_backup(
    settings: Settings,
    destination: Path | None = None,
    *,
    passphrase: str | None = None,
) -> BackupResult:
    """Create an online SQLite snapshot and a hash-verified archive.

    When ``passphrase`` is given, the finished archive is sealed with
    AES-256-GCM (see :mod:`lumina_runtime.crypto`) before it is written to
    disk; the manifest and per-file hashes inside describe the plaintext
    archive, exactly as an unencrypted backup would.
    """

    settings.prepare()
    if not settings.database_path.exists():
        raise BackupError("Lumina database does not exist yet")
    if passphrase and not crypto.available():
        raise BackupError(
            "encrypted backups require the optional 'cryptography' package; "
            "install it with: pip install -e '.[crypto]'"
        )
    created_at = utc_now()
    safe_stamp = created_at.replace(":", "").replace("-", "")
    suffix = ".luminabackup.enc" if passphrase else ".luminabackup"
    output = (
        destination.expanduser().resolve()
        if destination
        else (
            settings.home
            / "exports"
            / f"lumina-{safe_stamp}-{new_id('bk').split('_', 1)[1][:8]}{suffix}"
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

        archive_path = staging / "archive.zip"
        with zipfile.ZipFile(
            archive_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
        ) as archive:
            for name in ("manifest.json", database_copy.name, canon_copy.name):
                archive.write(staging / name, arcname=name)

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{output.name}.",
            dir=output.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            if passphrase:
                temporary.write_bytes(
                    crypto.encrypt_bytes(archive_path.read_bytes(), passphrase)
                )
            else:
                shutil.copyfile(archive_path, temporary)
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
        encrypted=bool(passphrase),
    )


def _load_archive_bytes(
    archive_path: Path,
    passphrase: str | None,
) -> tuple[bytes, bool]:
    """Read a backup file, transparently opening it if it is encrypted."""

    if not archive_path.is_file():
        raise BackupError(f"backup not found: {archive_path}")
    raw = archive_path.read_bytes()
    if not crypto.is_encrypted_envelope(raw):
        return raw, False
    if not passphrase:
        raise BackupError(
            "backup is encrypted; supply a passphrase "
            "(--passphrase or LUMINA_BACKUP_PASSPHRASE)"
        )
    try:
        return crypto.decrypt_bytes(raw, passphrase), True
    except crypto.CryptoUnavailable as exc:
        raise BackupError(str(exc)) from exc
    except crypto.CryptoError as exc:
        raise BackupError(f"backup decryption failed: {exc}") from exc


def _validate_zip_bytes(zip_bytes: bytes, staging: Path) -> dict[str, Any]:
    """Validate archive names, hashes, manifest, and SQLite integrity."""

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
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


def inspect_backup(
    archive_path: Path,
    *,
    passphrase: str | None = None,
) -> dict[str, Any]:
    """Validate archive names, hashes, manifest, and SQLite integrity.

    Transparently decrypts the archive first when it is a
    ``crypto.encrypt_bytes`` envelope; the returned manifest carries an
    ``"encrypted"`` flag reporting whether that happened.
    """

    archive_path = archive_path.expanduser().resolve()
    zip_bytes, encrypted = _load_archive_bytes(archive_path, passphrase)
    staging = Path(tempfile.mkdtemp(prefix="lumina-inspect-"))
    try:
        manifest = _validate_zip_bytes(zip_bytes, staging)
        manifest["encrypted"] = encrypted
        return manifest
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def restore_backup(
    settings: Settings,
    archive_path: Path,
    *,
    safety_copy: bool = True,
    passphrase: str | None = None,
) -> dict[str, Any]:
    """Restore state atomically after validation, preserving the prior database.

    If ``archive_path`` is encrypted, ``passphrase`` opens it. The automatic
    pre-restore safety copy (see ``safety_copy``) is sealed with the same
    passphrase, so restoring an encrypted backup never leaves an unencrypted
    copy of the prior state behind as a side effect.
    """

    archive_path = archive_path.expanduser().resolve()
    zip_bytes, encrypted = _load_archive_bytes(archive_path, passphrase)
    inspect_staging = Path(tempfile.mkdtemp(prefix="lumina-inspect-"))
    try:
        manifest = _validate_zip_bytes(zip_bytes, inspect_staging)
        manifest["encrypted"] = encrypted
    finally:
        shutil.rmtree(inspect_staging, ignore_errors=True)

    settings.prepare()
    staging = Path(tempfile.mkdtemp(prefix="lumina-restore-", dir=settings.home))
    previous: BackupResult | None = None
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            archive.extract("new-light-nexus.db", staging)
        if settings.database_path.exists() and safety_copy:
            previous = create_backup(settings, passphrase=passphrase)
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
        "restored_from": str(archive_path),
        "encrypted": encrypted,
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
        "format": "lumina-readable-export-v2",
        "exported_at": utc_now(),
        "workspace_id": runtime.workspace_id,
        "status": runtime.status(),
        "sessions": [
            {**session, "turns": runtime.database.list_turns(session["id"], 2000)}
            for session in sessions
        ],
        "memories": memories,
        "profile": runtime.database.list_profile_facts(runtime.workspace_id),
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
