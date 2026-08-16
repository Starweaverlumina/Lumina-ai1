from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from lumina_runtime import crypto
from lumina_runtime.backup import (
    BackupError,
    create_backup,
    export_workspace_json,
    inspect_backup,
    restore_backup,
)
from lumina_runtime.bridges import BridgeRouter, OfflineBridge
from lumina_runtime.config import Settings
from lumina_runtime.runtime import LuminaRuntime


ROOT = Path(__file__).resolve().parents[1]


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        home = Path(self.temp.name) / "home"
        self.settings = Settings(
            home=home,
            database_path=home / "nexus.db",
            canon_path=ROOT / "config" / "lumina-canon.json",
            bridge="offline",
            host="127.0.0.1",
            port=8765,
            workspace_roots=(ROOT,),
            ollama_base_url="http://127.0.0.1:11434",
            ollama_model="none",
            anthropic_model="none",
            generic_base_url=None,
            generic_model=None,
            generic_allow_remote=False,
        )
        self.runtime = LuminaRuntime(
            self.settings,
            router=BridgeRouter([OfflineBridge()]),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_backup_round_trip_restores_state(self) -> None:
        original = self.runtime.respond("Remember that recovery marker is indigo.")
        archive = Path(self.temp.name) / "snapshot.luminabackup"
        result = create_backup(self.settings, archive)
        self.assertEqual(result.path, str(archive))
        manifest = inspect_backup(archive)
        self.assertEqual(manifest["format"], "lumina-backup-v1")

        extra_session = self.runtime.create_session("Should disappear")
        self.assertIsNotNone(self.runtime.database.get_session(extra_session))
        restored = restore_backup(self.settings, archive, safety_copy=True)
        self.assertIsNotNone(restored["safety_copy"])

        recovered = LuminaRuntime(
            self.settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        self.assertIsNotNone(recovered.database.get_session(original.session_id))
        self.assertIsNone(recovered.database.get_session(extra_session))
        self.assertTrue(recovered.audit.verify().valid)

    def test_tampered_file_is_rejected(self) -> None:
        archive = Path(self.temp.name) / "good.luminabackup"
        create_backup(self.settings, archive)
        tampered = Path(self.temp.name) / "tampered.luminabackup"
        with zipfile.ZipFile(archive, "r") as source, zipfile.ZipFile(
            tampered,
            "w",
        ) as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "lumina-canon.json":
                    data += b"\n "
                target.writestr(name, data)
        with self.assertRaises(BackupError):
            inspect_backup(tampered)

    @unittest.skipUnless(
        crypto.available(),
        "optional 'cryptography' package is not installed",
    )
    def test_encrypted_backup_round_trip_restores_state(self) -> None:
        original = self.runtime.respond("Remember that vault marker is topaz.")
        archive = Path(self.temp.name) / "encrypted.luminabackup.enc"
        result = create_backup(self.settings, archive, passphrase="hunter2-passphrase")
        self.assertTrue(result.encrypted)
        self.assertTrue(crypto.is_encrypted_envelope(archive.read_bytes()))

        manifest = inspect_backup(archive, passphrase="hunter2-passphrase")
        self.assertTrue(manifest["encrypted"])
        self.assertEqual(manifest["format"], "lumina-backup-v1")

        extra_session = self.runtime.create_session("Should disappear too")
        restored = restore_backup(
            self.settings,
            archive,
            safety_copy=True,
            passphrase="hunter2-passphrase",
        )
        self.assertTrue(restored["encrypted"])
        self.assertIsNotNone(restored["safety_copy"])
        self.assertTrue(restored["safety_copy"]["encrypted"])
        safety_copy_path = Path(restored["safety_copy"]["path"])
        self.assertTrue(crypto.is_encrypted_envelope(safety_copy_path.read_bytes()))

        recovered = LuminaRuntime(
            self.settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        self.assertIsNotNone(recovered.database.get_session(original.session_id))
        self.assertIsNone(recovered.database.get_session(extra_session))

    @unittest.skipUnless(
        crypto.available(),
        "optional 'cryptography' package is not installed",
    )
    def test_encrypted_backup_without_passphrase_is_rejected(self) -> None:
        self.runtime.respond("Remember that locked marker is graphite.")
        archive = Path(self.temp.name) / "locked.luminabackup.enc"
        create_backup(self.settings, archive, passphrase="correct-passphrase")
        with self.assertRaises(BackupError):
            inspect_backup(archive)
        with self.assertRaises(BackupError):
            inspect_backup(archive, passphrase="wrong-passphrase")

    @unittest.skipUnless(
        crypto.available(),
        "optional 'cryptography' package is not installed",
    )
    def test_default_encrypted_filename_uses_enc_suffix(self) -> None:
        self.runtime.respond("Remember that suffix marker is amber.")
        result = create_backup(self.settings, passphrase="another-passphrase")
        self.assertTrue(result.path.endswith(".luminabackup.enc"))

    def test_unencrypted_backup_reports_not_encrypted(self) -> None:
        self.runtime.respond("Remember that plain marker is quartz.")
        archive = Path(self.temp.name) / "plain.luminabackup"
        result = create_backup(self.settings, archive)
        self.assertFalse(result.encrypted)
        manifest = inspect_backup(archive)
        self.assertFalse(manifest["encrypted"])

    def test_readable_export_contains_turns_without_embeddings(self) -> None:
        reply = self.runtime.respond("Remember that export marker is silver.")
        output = Path(self.temp.name) / "export.json"
        result = export_workspace_json(self.runtime, output)
        payload = json.loads(output.read_text("utf-8"))
        self.assertEqual(payload["format"], "lumina-readable-export-v2")
        session = next(
            item for item in payload["sessions"] if item["id"] == reply.session_id
        )
        self.assertEqual(len(session["turns"]), 2)
        self.assertTrue(payload["memories"])
        self.assertNotIn("embedding", payload["memories"][0])
        self.assertIn("goals", payload)
        self.assertIn("guardian_checkpoints", payload)
        self.assertEqual(result["path"], str(output))


if __name__ == "__main__":
    unittest.main()
