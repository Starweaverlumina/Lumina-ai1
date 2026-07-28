# Lumina Sovereign VM

This directory turns Lumina Runtime into a dedicated Linux guest. Linux
remains the operating-system kernel; `LuminaKernel` is the userspace
microkernel that owns Lumina's identity, state, cognition, model routing,
tools, health, and reversible shutdown.

## What the VM provides

- a standalone qcow2 disk with no host-directory mount;
- Lumina installed read-only under `/opt/lumina`;
- persistent state under `/var/lib/lumina`;
- an operator workspace under `/srv/lumina-workspace`;
- automatic `lumina.service` boot through systemd;
- five-minute health checks and daily verified backups;
- a non-root `lumina` account;
- SSH public-key authentication only;
- a loopback-only web console reached through an SSH tunnel;
- systemd capability removal and filesystem/device hardening.

The checked-in source is a reproducible VM build kit. A binary qcow2 image is
not committed because it is large and contains machine-specific SSH access.

## Host requirements

Recommended host: Ubuntu 24.04 on x86-64 with KVM enabled.

```bash
sudo apt install qemu-kvm qemu-utils libguestfs-tools
```

Download an official Ubuntu Server 24.04 LTS cloud image and verify its
published checksum before using it as the base. Keep that downloaded image
immutable.

## Build

Use an existing SSH public key. Never pass a private key.

```bash
./vm/build-image.sh \
  ubuntu-24.04-server-cloudimg-amd64.img \
  vm/output/lumina-sovereign.qcow2 \
  "$HOME/.ssh/id_ed25519.pub"
```

The builder refuses to overwrite an existing output. It converts the base into
a standalone disk, injects only the public key, installs the source and service
files, disables SSH passwords and root login, and validates the final qcow2.

## Boot

```bash
./vm/run-vm.sh vm/output/lumina-sovereign.qcow2
```

Defaults are 6 vCPUs, 12 GiB RAM, a 64 GiB disk, and host SSH port 2222. They
can be changed before launch:

```bash
LUMINA_VM_VCPUS=8 \
LUMINA_VM_MEMORY_MIB=16384 \
LUMINA_VM_SSH_PORT=2222 \
./vm/run-vm.sh vm/output/lumina-sovereign.qcow2
```

The launcher uses KVM when available and otherwise falls back to slower QEMU
software emulation.

## Enter and open Lumina

```bash
ssh -p 2222 lumina@127.0.0.1
```

Check the kernel and neural network:

```bash
lumina kernel-status
lumina neural-status
systemctl status lumina.service
```

Create a private tunnel from the host:

```bash
ssh -N -p 2222 \
  -L 8765:127.0.0.1:8765 \
  lumina@127.0.0.1
```

Then open `http://127.0.0.1:8765` on the host. The QEMU launcher does not
forward port 8765 directly.

## Language model

Lumina boots even without a large language model and reports the offline
bridge honestly. Install Ollama inside the VM separately when enough CPU/RAM
is available, or add an explicitly approved model boundary later. Model
weights are not baked into this image.

## Verify

```bash
./vm/verify-vm.sh
./vm/verify-vm.sh vm/output/lumina-sovereign.qcow2
```

The first command validates source layout, policy, manifest, and shell syntax.
The optional image argument also runs `qemu-img check`.
