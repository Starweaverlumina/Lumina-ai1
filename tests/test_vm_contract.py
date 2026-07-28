from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class VMContractTests(unittest.TestCase):
    def test_manifest_is_hardened_and_loopback_only(self) -> None:
        manifest = json.loads(
            (ROOT / "vm/lumina-vm.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["hypervisor"], "qemu-kvm")
        self.assertEqual(manifest["network"]["console_bind"], "127.0.0.1")
        self.assertFalse(manifest["network"]["direct_console_exposure"])
        self.assertFalse(manifest["security"]["root_login"])
        self.assertFalse(manifest["security"]["password_authentication"])
        self.assertFalse(manifest["security"]["lumina_runs_as_root"])
        self.assertFalse(manifest["security"]["host_filesystem_mount"])
        self.assertTrue(
            manifest["security"]["model_tool_writes_require_approval"]
        )

    def test_systemd_service_runs_non_root_with_narrow_write_paths(self) -> None:
        service = (ROOT / "vm/systemd/lumina.service").read_text(
            encoding="utf-8"
        )
        self.assertIn("User=lumina", service)
        self.assertIn("NoNewPrivileges=true", service)
        self.assertIn("ProtectSystem=strict", service)
        self.assertIn("CapabilityBoundingSet=", service)
        self.assertIn(
            "ReadWritePaths=/var/lib/lumina /srv/lumina-workspace",
            service,
        )

    def test_ssh_policy_disables_password_and_root_login(self) -> None:
        policy = (ROOT / "vm/config/90-lumina-sshd.conf").read_text(
            encoding="utf-8"
        )
        self.assertIn("PermitRootLogin no", policy)
        self.assertIn("PasswordAuthentication no", policy)
        self.assertIn("AllowUsers lumina", policy)


if __name__ == "__main__":
    unittest.main()
