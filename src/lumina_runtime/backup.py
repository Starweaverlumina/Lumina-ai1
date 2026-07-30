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
from .memory_vault import MAX_DOCUMENT_BYTES, MemoryVault, split_markdown
from .utils import canonical_json, new_id, utc_now


BACKUP_FORMAT = "lumina-backup-v2"
SUPPORTED_BACKUP_FORMATS = {"lumina-backup-v1", BACKUP_FORMAT}


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BackupResult:
    path: str
    created_at: str
    database_sha256: str
    canon_sha256: str
    bytes: int
    vault_files: int = 0
    vault_bytes: int = 0
    vault_integrity: str = "verified"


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


def _vault_source_issues(database_path: Path, vault: MemoryVault) -> list[str]:
    """Cross-check tracked source files and deterministic fragments."""

    issues: list[str] = []
    connection = sqlite3.connect(
        f"{database_path.as_uri()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    try:
        table = connection.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'memory_sources'
            """
        ).fetchone()
        if table is None:
            return issues
        sources = connection.execute(
            """
            SELECT id, title, relative_path, sha256, byte_count, state
            FROM memory_sources ORDER BY id
            """
        ).fetchall()
        for source in sources:
            source_id = str(source["id"])
            integrity = vault.verify(
                relative_path=str(source["relative_path"]),
                expected_sha256=str(source["sha256"]),
                expected_bytes=int(source["byte_count"]),
            )
            if not integrity["valid"]:
                issues.append(f"{source_id}:{integrity['status']}")
                continue
            if source["state"] != "indexed":
                continue
            try:
                fragments = split_markdown(
                    str(source["title"]),
                    vault.read(str(source["relative_path"])),
                )
            except (OSError, RuntimeError, ValueError):
                issues.append(f"{source_id}:fragmentation_failed")
                continue
            indexed = connection.execute(
                """
                SELECT id, source_fragment_index, content, content_sha256
                FROM memories
                WHERE source_document_id = ?
                ORDER BY source_fragment_index, id
                """,
                (source_id,),
            ).fetchall()
            by_index = {fragment.index: fragment for fragment in fragments}
            if len(indexed) != len(fragments):
                issues.append(f"{source_id}:fragment_count")
                continue
            for memory in indexed:
                fragment = by_index.get(memory["source_fragment_index"])
                if (
                    fragment is None
                    or fragment.content != memory["content"]
                    or fragment.content_sha256 != memory["content_sha256"]
                ):
                    issues.append(f"{source_id}:fragment_mismatch")
                    break
    finally:
        connection.close()
    return issues


def create_backup(
    settings: Settings,
    destination: Path | None = None,
    *,
    require_source_integrity: bool = True,
) -> BackupResult:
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
        files = {
            database_copy.name: {
                "sha256": _sha256(database_copy),
                "bytes": database_copy.stat().st_size,
            },
            canon_copy.name: {
                "sha256": _sha256(canon_copy),
                "bytes": canon_copy.stat().st_size,
            },
        }
        vault_files = 0
        vault_bytes = 0
        vault = MemoryVault(settings.memory_vault_path)
        for relative, source_path in vault.iter_files():
            archive_name = f"memory-vault/{relative}"
            destination_path = staging / Path(*archive_name.split("/"))
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, destination_path)
            size = destination_path.stat().st_size
            files[archive_name] = {
                "sha256": _sha256(destination_path),
                "bytes": size,
            }
            vault_files += 1
            vault_bytes += size
        vault_issues = _vault_source_issues(
            database_copy,
            MemoryVault(staging / "memory-vault"),
        )
        if vault_issues and require_source_integrity:
            raise BackupError(
                "memory-vault source integrity failed: "
                + ", ".join(vault_issues[:10])
            )
        vault_integrity = "verified" if not vault_issues else "unverified"
        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": created_at,
            "memory_vault_included": True,
            "memory_vault_integrity": vault_integrity,
            "files": files,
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
                for name in ("manifest.json", *sorted(files)):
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
        vault_files=vault_files,
        vault_bytes=vault_bytes,
        vault_integrity=vault_integrity,
    )


def inspect_backup(archive_path: Path) -> dict[str, Any]:
    """Validate archive names, hashes, manifest, and SQLite integrity."""

    archive_path = archive_path.expanduser().resolve()
    if not archive_path.is_file():
        raise BackupError(f"backup not found: {archive_path}")
    staging = Path(tempfile.mkdtemp(prefix="lumina-inspect-"))
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            raw_names = [info.filename for info in infos]
            if len(raw_names) != len(set(raw_names)):
                raise BackupError("backup contains duplicate member names")
            names = set(raw_names)
            if "manifest.json" not in names:
                raise BackupError("backup manifest is missing")
            total_size = sum(info.file_size for info in infos)
            if total_size > 8_000_000_000:
                raise BackupError("backup expands beyond the eight-gigabyte limit")
            for info in infos:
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
            try:
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BackupError("backup manifest is invalid") from exc
            backup_format = manifest.get("format")
            if backup_format not in SUPPORTED_BACKUP_FORMATS:
                raise BackupError("unsupported backup format")
            records = manifest.get("files")
            if not isinstance(records, dict):
                raise BackupError("backup file manifest is invalid")
            expected = {"manifest.json", *records}
            if names != expected:
                raise BackupError("backup contains unexpected or missing files")
            for required in ("new-light-nexus.db", "lumina-canon.json"):
                if required not in records:
                    raise BackupError(f"manifest record missing: {required}")
            if backup_format == BACKUP_FORMAT and not isinstance(
                manifest.get("memory_vault_included"), bool
            ):
                raise BackupError("memory-vault inclusion marker is missing")
            if backup_format == BACKUP_FORMAT and manifest.get(
                "memory_vault_integrity"
            ) not in {"verified", "unverified"}:
                raise BackupError("memory-vault integrity marker is invalid")
            archive.extractall(staging)
        for name, record in manifest["files"].items():
            if not isinstance(record, dict):
                raise BackupError(f"manifest record missing: {name}")
            member = Path(name)
            if member.is_absolute() or ".." in member.parts:
                raise BackupError("manifest contains an unsafe path")
            file_path = staging / member
            if not file_path.is_file():
                raise BackupError(f"backup file is missing: {name}")
            if _sha256(file_path) != record.get("sha256"):
                raise BackupError(f"hash mismatch: {name}")
            if file_path.stat().st_size != record.get("bytes"):
                raise BackupError(f"size mismatch: {name}")
            if name.startswith("memory-vault/"):
                if file_path.stat().st_size > MAX_DOCUMENT_BYTES:
                    raise BackupError("memory-vault document exceeds the size limit")
                try:
                    file_path.read_text("utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    raise BackupError("memory-vault document is not UTF-8") from exc
        _sqlite_integrity(staging / "new-light-nexus.db")
        if (
            manifest["format"] == BACKUP_FORMAT
            and manifest["memory_vault_integrity"] == "verified"
        ):
            issues = _vault_source_issues(
                staging / "new-light-nexus.db",
                MemoryVault(staging / "memory-vault"),
            )
            if issues:
                raise BackupError(
                    "memory-vault source cross-check failed: "
                    + ", ".join(issues[:10])
                )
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
    allow_unverified_source_vault: bool = False,
) -> dict[str, Any]:
    """Restore SQLite and its Markdown source vault as one rollback unit."""

    manifest = inspect_backup(archive_path)
    if (
        manifest["format"] == BACKUP_FORMAT
        and manifest.get("memory_vault_integrity") != "verified"
        and not allow_unverified_source_vault
    ):
        raise BackupError(
            "backup has an unverified memory vault; explicit override required"
        )
    settings.prepare()
    staging = Path(tempfile.mkdtemp(prefix="lumina-restore-", dir=settings.home))
    previous: BackupResult | None = None
    previous_vault: Path | None = None
    replacement_vault: Path | None = None
    vault_swapped = False
    succeeded = False
    try:
        with zipfile.ZipFile(archive_path.expanduser().resolve(), "r") as archive:
            archive.extract("new-light-nexus.db", staging)
            for name in manifest["files"]:
                if name.startswith("memory-vault/"):
                    archive.extract(name, staging)
        if settings.database_path.exists() and safety_copy:
            previous = create_backup(
                settings,
                require_source_integrity=False,
            )

        restore_vault = (
            manifest["format"] == BACKUP_FORMAT
            and bool(manifest.get("memory_vault_included"))
        )
        if restore_vault:
            incoming_vault = staging / "memory-vault"
            incoming_vault.mkdir(parents=True, exist_ok=True)
            vault_parent = settings.memory_vault_path.parent
            replacement_vault = Path(
                tempfile.mkdtemp(prefix=".memory-vault.restore-", dir=vault_parent)
            )
            shutil.copytree(
                incoming_vault,
                replacement_vault,
                dirs_exist_ok=True,
            )
            previous_vault = vault_parent / (
                f".memory-vault.previous-{new_id('restore').split('_', 1)[1]}"
            )
            if settings.memory_vault_path.exists():
                settings.memory_vault_path.rename(previous_vault)
            try:
                replacement_vault.rename(settings.memory_vault_path)
            except Exception:
                if previous_vault.exists():
                    previous_vault.rename(settings.memory_vault_path)
                raise
            vault_swapped = True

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
        succeeded = True
    except Exception:
        if vault_swapped:
            shutil.rmtree(settings.memory_vault_path, ignore_errors=True)
            if previous_vault is not None and previous_vault.exists():
                previous_vault.rename(settings.memory_vault_path)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if replacement_vault is not None:
            shutil.rmtree(replacement_vault, ignore_errors=True)
        if succeeded and previous_vault is not None:
            shutil.rmtree(previous_vault, ignore_errors=True)
    return {
        "restored_from": str(archive_path.expanduser().resolve()),
        "created_at": manifest["created_at"],
        "database_sha256": manifest["files"]["new-light-nexus.db"]["sha256"],
        "memory_vault_restored": restore_vault,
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
        "format": "lumina-readable-export-v4",
        "exported_at": utc_now(),
        "workspace_id": runtime.workspace_id,
        "status": runtime.status(),
        "sessions": [
            {**session, "turns": runtime.database.list_turns(session["id"], 2000)}
            for session in sessions
        ],
        "memories": memories,
        "memory_sources": runtime.database.list_memory_sources(
            runtime.workspace_id,
            limit=10_000,
        ),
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
