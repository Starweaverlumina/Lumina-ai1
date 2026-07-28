# Lumina Kernel, Neural Core, and Sovereign VM

## Implemented boundary

Lumina v0.2.0 uses two different meanings of kernel and keeps them explicit:

1. Linux is the operating-system kernel. It owns hardware, processes, memory
   protection, networking, and virtualization.
2. `LuminaKernel` is a userspace microkernel. It owns Lumina's boot identity,
   component registry, health gates, operational state, panic boundary, and
   reversible shutdown.

Writing a new hardware kernel would discard decades of tested drivers and
isolation without improving Lumina's reasoning. Running a narrowly privileged
Lumina kernel inside a dedicated Linux guest gives the project the useful
boundary now while leaving experimental OS work as a separate future branch.

## Lumina userspace kernel

The kernel state machine is:

```text
cold → booting → ready
                 └→ degraded
       failure ───→ panic
ready/degraded → shutting_down → stopped
```

Registered components currently include:

- New Light Nexus;
- canon and persona policy;
- tamper-evident audit chain;
- Adaptive Neural Guardian;
- CTM and Inverted Fractal Ball cognition;
- model bridge router;
- typed tool and approval boundary;
- optional external AEGIS adapter.

A required component health failure prevents conversational work. An optional
failure produces a degraded state. Every process boot receives a unique boot
ID and records a kernel audit event. Shutdown stops the userspace lifecycle
without deleting state.

Inspect it with:

```bash
lumina kernel-status
```

## Persistent neural core

Guardian now contains a real trainable neural network:

- input: deterministic signed-hash interaction vector;
- network: tied-weight tanh autoencoder;
- default shape: `256 → 16 → 256`;
- training: bounded gradient descent;
- trigger: only `guardian-learn` with an explicitly reviewed interaction;
- persistence: canonical JSON inside a SHA-256-verified Guardian checkpoint;
- use: neural similarity contributes 20% of Guardian recall ranking;
- rollback unit: the complete versioned Guardian checkpoint.

Raw vector similarity, neural similarity, and review quality remain distinct.
The network never writes source, invokes tools, approves requests, alters model
weights, or establishes that recalled material is true.

Inspect it with:

```bash
lumina neural-status
```

Teach one reviewed example with:

```bash
lumina guardian-learn \
  "How should continuity be preserved?" \
  "Use a verified local checkpoint." \
  --quality 0.95
```

## Sovereign VM

`vm/` provides a real QEMU/KVM deployment contract:

```text
Host Linux
└── QEMU/KVM boundary
    └── Ubuntu Linux guest
        ├── systemd
        ├── lumina.service (non-root)
        │   └── LuminaKernel
        │       ├── New Light Nexus
        │       ├── Guardian neural core
        │       ├── CTM + fractal cognition
        │       ├── model bridges
        │       └── typed tools + approvals
        ├── lumina-health.timer
        └── lumina-backup.timer
```

The build kit creates a standalone qcow2 disk and does not mount the host
filesystem. Root SSH login and password authentication are disabled. Lumina
runs as the `lumina` user with an empty capability bounding set, strict
filesystem protection, and only two writable guest locations.

The console binds to `127.0.0.1` inside the guest. QEMU forwards only SSH to
host loopback; console access uses an SSH local-port tunnel.

## Verification state

Implemented and tested:

- kernel lifecycle and failure gates;
- deterministic neural initialization and training;
- checkpoint round-trip and malformed-state rejection;
- neural Guardian integration;
- VM manifest and security-policy validation;
- systemd and SSH hardening assertions;
- shell syntax for the image builder and launcher.

Not executed in the current build container:

- nested KVM boot;
- Ubuntu base-image customization;
- live systemd guest boot;
- Ollama model execution inside the guest.

Those require QEMU/KVM, libguestfs, a verified Ubuntu cloud image, and the
operator's SSH public key on the deployment host. The repository never stores
that key or a machine-specific binary disk.
