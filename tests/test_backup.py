from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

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
        imported = self.runtime.import_memory_markdown(
            title="Recovery Notes",
            content="# Recovery\n\nThe vault marker is cobalt.\n",
            origin="unit-test",
        )
        source = imported["source"]
        archive = Path(self.temp.name) / "snapshot.luminabackup"
        result = create_backup(self.settings, archive)
        self.assertEqual(result.path, str(archive))
        self.assertEqual(result.vault_files, 1)
        manifest = inspect_backup(archive)
        self.assertEqual(manifest["format"], "lumina-backup-v2")
        self.assertTrue(manifest["memory_vault_included"])

        extra_session = self.runtime.create_session("Should disappear")
        self.assertIsNotNone(self.runtime.database.get_session(extra_session))
        vault_path = self.settings.memory_vault_path / source["relative_path"]
        vault_path.write_text("# corrupted\n", encoding="utf-8")
        restored = restore_backup(self.settings, archive, safety_copy=True)
        self.assertIsNotNone(restored["safety_copy"])
        self.assertEqual(
            restored["safety_copy"]["vault_integrity"],
            "unverified",
        )
        with self.assertRaises(BackupError):
            restore_backup(
                self.settings,
                Path(restored["safety_copy"]["path"]),
                safety_copy=False,
            )
        self.assertTrue(restored["memory_vault_restored"])

        recovered = LuminaRuntime(
            self.settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        self.assertIsNotNone(recovered.database.get_session(original.session_id))
        self.assertIsNone(recovered.database.get_session(extra_session))
        self.assertTrue(
            recovered.verify_memory_source(source["id"])["integrity"]["valid"]
        )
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

    def test_regular_backup_refuses_inconsistent_memory_source(self) -> None:
        imported = self.runtime.import_memory_markdown(
            title="Integrity Source",
            content="# Integrity\n\nOriginal source bytes.\n",
            origin="unit-test",
        )
        source = imported["source"]
        path = self.settings.memory_vault_path / source["relative_path"]
        path.write_text("# changed\n", encoding="utf-8")
        with self.assertRaises(BackupError):
            create_backup(
                self.settings,
                Path(self.temp.name) / "should-not-exist.luminabackup",
            )

    def test_legacy_v1_backup_remains_inspectable(self) -> None:
        current = Path(self.temp.name) / "current.luminabackup"
        create_backup(self.settings, current)
        legacy = Path(self.temp.name) / "legacy.luminabackup"
        with zipfile.ZipFile(current, "r") as source:
            manifest = json.loads(source.read("manifest.json"))
            manifest["format"] = "lumina-backup-v1"
            manifest.pop("memory_vault_included")
            manifest.pop("memory_vault_integrity")
            with zipfile.ZipFile(legacy, "w") as target:
                target.writestr(
                    "manifest.json",
                    json.dumps(manifest, sort_keys=True),
                )
                target.writestr(
                    "new-light-nexus.db",
                    source.read("new-light-nexus.db"),
                )
                target.writestr(
                    "lumina-canon.json",
                    source.read("lumina-canon.json"),
                )
        self.assertEqual(
            inspect_backup(legacy)["format"],
            "lumina-backup-v1",
        )

    def test_readable_export_contains_turns_without_embeddings(self) -> None:
        reply = self.runtime.respond("Remember that export marker is silver.")
        output = Path(self.temp.name) / "export.json"
        imported = self.runtime.import_memory_markdown(
            title="Export Source",
            content="# Export\n\nReadable Markdown provenance.\n",
            origin="unit-test",
        )
        self.assertTrue(imported["source_created"])
        result = export_workspace_json(self.runtime, output)
        payload = json.loads(output.read_text("utf-8"))
        self.assertEqual(payload["format"], "lumina-readable-export-v4")
        self.assertIn("curiosity", payload)
        self.assertIn("emotion_signals", payload)
        self.assertIn("consent_records", payload)
        self.assertIn("care_records", payload)
        session = next(
            item for item in payload["sessions"] if item["id"] == reply.session_id
        )
        self.assertEqual(len(session["turns"]), 2)
        self.assertTrue(payload["memories"])
        self.assertNotIn("embedding", payload["memories"][0])
        self.assertEqual(len(payload["memory_sources"]), 1)
        self.assertIn("goals", payload)
        self.assertIn("guardian_checkpoints", payload)
        self.assertEqual(result["path"], str(output))


if __name__ == "__main__":
    unittest.main()
