from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from lumina_runtime.release import ReleaseError, build_release, verify_release


ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_source_release_is_hash_verified_and_excludes_env(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = build_release(ROOT, Path(directory))
            verification = verify_release(Path(result.archive))
            self.assertTrue(verification["valid"])
            with zipfile.ZipFile(result.archive, "r") as archive:
                names = archive.namelist()
            self.assertFalse(any(name.endswith("/.env") for name in names))
            self.assertTrue(any(name.endswith("/.env.example") for name in names))
            self.assertTrue(any(name.endswith("/RELEASE_MANIFEST.json") for name in names))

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


if __name__ == "__main__":
    unittest.main()
