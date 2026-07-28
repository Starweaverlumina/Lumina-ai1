#!/usr/bin/env python3
"""Validate the checked-in Lumina VM contract and hardening files."""

from __future__ import annotations

import json
import sys
from pathlib import Path


REQUIRED_FILES = (
    "vm/build-image.sh",
    "vm/run-vm.sh",
    "vm/bin/lumina",
    "vm/config/lumina.env",
    "vm/config/90-lumina-sshd.conf",
    "vm/systemd/lumina.service",
    "vm/systemd/lumina-health.service",
    "vm/systemd/lumina-health.timer",
    "vm/systemd/lumina-backup.service",
    "vm/systemd/lumina-backup.timer",
)


def validate(manifest_path: Path, project_root: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("VM manifest schema_version must be 1")
    if manifest.get("hypervisor") != "qemu-kvm":
        raise ValueError("VM hypervisor must be qemu-kvm")

    resources = manifest.get("resources")
    if not isinstance(resources, dict):
        raise ValueError("VM resources must be an object")
    if int(resources.get("vcpu_default", 0)) < 2:
        raise ValueError("VM requires at least two default vCPUs")
    if int(resources.get("memory_mib_default", 0)) < 4096:
        raise ValueError("VM requires at least 4096 MiB default memory")
    if int(resources.get("disk_gib_default", 0)) < 32:
        raise ValueError("VM requires at least 32 GiB default disk")

    network = manifest.get("network")
    if not isinstance(network, dict):
        raise ValueError("VM network must be an object")
    if network.get("console_bind") != "127.0.0.1":
        raise ValueError("Lumina console must bind to guest loopback")
    if network.get("direct_console_exposure") is not False:
        raise ValueError("VM console must not be directly exposed")

    security = manifest.get("security")
    if not isinstance(security, dict):
        raise ValueError("VM security must be an object")
    required_security = {
        "root_login": False,
        "password_authentication": False,
        "ssh_key_required": True,
        "lumina_runs_as_root": False,
        "general_shell_tool": False,
        "host_filesystem_mount": False,
        "model_tool_writes_require_approval": True,
        "state_backup_timer": True,
    }
    for key, expected in required_security.items():
        if security.get(key) is not expected:
            raise ValueError(f"VM security field {key} must be {expected}")

    missing = [
        relative
        for relative in REQUIRED_FILES
        if not (project_root / relative).is_file()
    ]
    if missing:
        raise ValueError("missing VM file(s): " + ", ".join(missing))

    service = (project_root / "vm/systemd/lumina.service").read_text(
        encoding="utf-8"
    )
    for directive in (
        "User=lumina",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "CapabilityBoundingSet=",
        "ReadWritePaths=/var/lib/lumina /srv/lumina-workspace",
    ):
        if directive not in service:
            raise ValueError(f"lumina.service missing {directive}")

    sshd = (project_root / "vm/config/90-lumina-sshd.conf").read_text(
        encoding="utf-8"
    )
    for directive in (
        "PermitRootLogin no",
        "PasswordAuthentication no",
        "AllowUsers lumina",
    ):
        if directive not in sshd:
            raise ValueError(f"SSH policy missing {directive}")

    return {
        "valid": True,
        "manifest": str(manifest_path),
        "checked_files": len(REQUIRED_FILES),
        "console_bind": network["console_bind"],
        "lumina_runs_as_root": security["lumina_runs_as_root"],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage: validate_vm_contract.py MANIFEST PROJECT_ROOT",
            file=sys.stderr,
        )
        return 64
    try:
        result = validate(Path(argv[1]).resolve(), Path(argv[2]).resolve())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"VM contract invalid: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
