from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from lumina_runtime.release import (
    ReleaseError,
    _collect,
    build_release,
    verify_release,
)


ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_source_release_is_hash_verified_and_excludes_env(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = build_release(ROOT, Path(directory))
            verification = verify_release(Path(result.archive))
            self.assertTrue(verification["valid"])
            with zipfile.ZipFile(result.archive, "r") as archive:
                names = archive.namelist()
                builder = next(
                    info
                    for info in archive.infolist()
                    if info.filename.endswith("/vm/build-image.sh")
                )
            self.assertFalse(any(name.endswith("/.env") for name in names))
            self.assertTrue(any(name.endswith("/.env.example") for name in names))
            self.assertTrue(any(name.endswith("/RELEASE_MANIFEST.json") for name in names))
            self.assertTrue(any(name.endswith("/vm/lumina-vm.json") for name in names))
            self.assertEqual((builder.external_attr >> 16) & 0o777, 0o755)

    def test_tampered_release_member_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = build_release(ROOT, root)
            tampered = root / "tampered.zip"
            with zipfile.ZipFile(result.archive, "r") as source, zipfile.ZipFile(
                tampered,
                "w",
            ) as target:
                for info in source.infolist():
                    data = source.read(info.filename)
                    if info.filename.endswith("/README.md"):
                        data += b"\ntampered\n"
                    target.writestr(info, data)
            with self.assertRaises(ReleaseError):
                verify_release(tampered)

    def test_vm_disks_and_secret_staging_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").write_text(
                "[project]\nname='test'\n",
                encoding="utf-8",
            )
            (root / "vm/bin").mkdir(parents=True)
            (root / "vm/output").mkdir(parents=True)
            (root / "vm/secrets").mkdir(parents=True)
            (root / "vm/bin/lumina").write_text("safe", encoding="utf-8")
            (root / "vm/output/lumina.qcow2").write_bytes(b"disk")
            (root / "vm/secrets/key").write_text("secret", encoding="utf-8")
            relative = {
                path.relative_to(root).as_posix()
                for path in _collect(root)
            }
            self.assertIn("vm/bin/lumina", relative)
            self.assertNotIn("vm/output/lumina.qcow2", relative)
            self.assertNotIn("vm/secrets/key", relative)


if __name__ == "__main__":
    unittest.main()
