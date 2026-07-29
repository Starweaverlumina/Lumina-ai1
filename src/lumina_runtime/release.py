"""Build and verify a secret-resistant Lumina source release archive."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from . import __version__
from .utils import utc_now


class ReleaseError(RuntimeError):
    pass


INCLUDED_FILES = {
    ".env.example",
    ".gitignore",
    "LICENSE",
    "PROJECT_LEDGER.md",
    "README.md",
    "SECURITY.md",
    "pyproject.toml",
}
INCLUDED_DIRECTORIES = {
    ".github",
    "config",
    "docs",
    "examples",
    "scripts",
    "src",
    "tests",
    "vm",
}


@dataclass(frozen=True, slots=True)
class ReleaseResult:
    archive: str
    archive_sha256: str
    version: str
    files: int
    bytes: int
    manifest_sha256: str


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_timestamp() -> tuple[str, tuple[int, int, int, int, int, int]]:
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    if raw:
        try:
            instant = datetime.fromtimestamp(int(raw), tz=UTC)
        except (ValueError, OSError) as exc:
            raise ReleaseError("SOURCE_DATE_EPOCH must be a valid Unix timestamp") from exc
        instant = max(instant, datetime(1980, 1, 1, tzinfo=UTC))
        return instant.isoformat(), (
            instant.year,
            instant.month,
            instant.day,
            instant.hour,
            instant.minute,
            instant.second,
        )
    return utc_now(), (2026, 7, 28, 0, 0, 0)


def _collect(project_root: Path) -> list[Path]:
    files: list[Path] = []
    for name in sorted(INCLUDED_FILES):
        candidate = project_root / name
        if candidate.is_file() and not candidate.is_symlink():
            files.append(candidate)
    for directory in sorted(INCLUDED_DIRECTORIES):
        root = project_root / directory
        if not root.is_dir() or root.is_symlink():
            continue
        for candidate in sorted(root.rglob("*")):
            relative = candidate.relative_to(project_root)
            excluded_vm_path = (
                len(relative.parts) >= 2
                and relative.parts[0] == "vm"
                and relative.parts[1] in {"output", "secrets"}
            )
            if (
                candidate.is_file()
                and not candidate.is_symlink()
                and not excluded_vm_path
                and "__pycache__" not in candidate.parts
                and not any(part.endswith(".egg-info") for part in candidate.parts)
                and candidate.suffix not in {".pyc", ".pyo"}
                and candidate.suffix not in {".img", ".qcow2"}
            ):
                files.append(candidate)
    if not any(path.name == "pyproject.toml" for path in files):
        raise ReleaseError("project root does not contain pyproject.toml")
    return files


def build_release(
    project_root: Path,
    output_dir: Path,
    *,
    version: str | None = None,
) -> ReleaseResult:
    project_root = project_root.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    version = version or __version__
    output_dir.mkdir(parents=True, exist_ok=True)
    files = _collect(project_root)
    built_at, zip_time = _source_timestamp()
    records: dict[str, dict[str, Any]] = {}
    content: dict[str, bytes] = {}
    for path in files:
        relative = path.relative_to(project_root).as_posix()
        data = path.read_bytes()
        content[relative] = data
        records[relative] = {
            "sha256": _hash_bytes(data),
            "bytes": len(data),
            "mode": "0755" if os.access(path, os.X_OK) else "0644",
        }
    manifest = {
        "format": "lumina-source-release-v1",
        "version": version,
        "built_at": built_at,
        "root": f"lumina-runtime-{version}",
        "files": records,
        "truth_boundary": {
            "live_model_bundled": False,
            "tft_trained": False,
            "deep_surv_trained": False,
            "aegis_privileged_broker_bundled": False,
            "frontier_language_model_bundled": False,
            "machine_specific_vm_disk_bundled": False,
        },
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    archive_path = output_dir / f"lumina-runtime-{version}.zip"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{archive_path.name}.",
        dir=output_dir,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    prefix = f"lumina-runtime-{version}"
    try:
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
        ) as archive:
            for relative in sorted(content):
                info = zipfile.ZipInfo(f"{prefix}/{relative}", date_time=zip_time)
                info.compress_type = zipfile.ZIP_DEFLATED
                file_mode = int(records[relative]["mode"], 8)
                info.external_attr = (0o100000 | file_mode) << 16
                archive.writestr(info, content[relative])
            info = zipfile.ZipInfo(
                f"{prefix}/RELEASE_MANIFEST.json",
                date_time=zip_time,
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, manifest_bytes)
        os.replace(temporary, archive_path)
    finally:
        temporary.unlink(missing_ok=True)
    verification = verify_release(archive_path)
    return ReleaseResult(
        archive=str(archive_path),
        archive_sha256=_hash_file(archive_path),
        version=version,
        files=len(records),
        bytes=archive_path.stat().st_size,
        manifest_sha256=verification["manifest_sha256"],
    )


def verify_release(archive_path: Path) -> dict[str, Any]:
    archive_path = archive_path.expanduser().resolve()
    if not archive_path.is_file():
        raise ReleaseError(f"release archive not found: {archive_path}")
    try:
        archive = zipfile.ZipFile(archive_path, "r")
    except zipfile.BadZipFile as exc:
        raise ReleaseError("release archive is not a valid ZIP") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > 5000:
            raise ReleaseError("release archive contains too many files")
        if sum(info.file_size for info in infos) > 250_000_000:
            raise ReleaseError("release archive expands beyond the size limit")
        if any(info.file_size > 25_000_000 for info in infos):
            raise ReleaseError("release archive contains an oversized file")
        if any(
            info.compress_size > 0 and info.file_size / info.compress_size > 1000
            for info in infos
        ):
            raise ReleaseError("release archive has an unsafe compression ratio")
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ReleaseError("release archive contains duplicate names")
        if not names:
            raise ReleaseError("release archive is empty")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or len(path.parts) < 2:
                raise ReleaseError("release archive contains an unsafe path")
        manifest_names = [
            name for name in names if name.endswith("/RELEASE_MANIFEST.json")
        ]
        if len(manifest_names) != 1:
            raise ReleaseError("release archive must contain exactly one manifest")
        manifest_bytes = archive.read(manifest_names[0])
        try:
            manifest = json.loads(manifest_bytes)
        except json.JSONDecodeError as exc:
            raise ReleaseError("release manifest is invalid JSON") from exc
        if manifest.get("format") != "lumina-source-release-v1":
            raise ReleaseError("unsupported release manifest format")
        prefix = manifest.get("root")
        if not isinstance(prefix, str) or not prefix:
            raise ReleaseError("release manifest root is invalid")
        expected_names = {
            f"{prefix}/{relative}"
            for relative in manifest.get("files", {})
        }
        expected_names.add(f"{prefix}/RELEASE_MANIFEST.json")
        if set(names) != expected_names:
            raise ReleaseError("release files do not match the manifest")
        for relative, record in manifest["files"].items():
            if not isinstance(record, dict):
                raise ReleaseError(f"invalid release record: {relative}")
            data = archive.read(f"{prefix}/{relative}")
            if len(data) != record.get("bytes"):
                raise ReleaseError(f"release size mismatch: {relative}")
            if _hash_bytes(data) != record.get("sha256"):
                raise ReleaseError(f"release hash mismatch: {relative}")
    return {
        "valid": True,
        "version": manifest["version"],
        "files": len(manifest["files"]),
        "manifest_sha256": _hash_bytes(manifest_bytes),
        "archive_sha256": _hash_file(archive_path),
    }
