#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 1 ]]; then
  echo "Usage: $0 LUMINA_IMAGE.qcow2" >&2
  exit 64
fi

image="$(realpath -m -- "$1")"
memory_mib="${LUMINA_VM_MEMORY_MIB:-12288}"
vcpus="${LUMINA_VM_VCPUS:-6}"
ssh_port="${LUMINA_VM_SSH_PORT:-2222}"

for command_name in qemu-system-x86_64 qemu-img realpath; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "Missing required command: $command_name" >&2
    exit 69
  fi
done
if [[ ! -f "$image" ]]; then
  echo "VM image is not a regular file: $image" >&2
  exit 66
fi
for numeric_value in "$memory_mib" "$vcpus" "$ssh_port"; do
  if [[ ! "$numeric_value" =~ ^[1-9][0-9]*$ ]]; then
    echo "VM resource and port values must be positive integers." >&2
    exit 64
  fi
done
if (( memory_mib < 4096 || vcpus > 32 || ssh_port > 65535 )); then
  echo "Require at least 4096 MiB RAM, at most 32 vCPUs, and a valid port." >&2
  exit 64
fi

qemu-img check "$image" >/dev/null

acceleration=(-accel "tcg,thread=multi" -cpu max)
if [[ -r /dev/kvm && -w /dev/kvm ]]; then
  acceleration=(-accel kvm -cpu host)
fi

echo "Starting Lumina VM."
echo "SSH: ssh -p $ssh_port lumina@127.0.0.1"
echo "Console tunnel: ssh -N -p $ssh_port -L 8765:127.0.0.1:8765 lumina@127.0.0.1"
echo "The VM console remains private; no host directory is mounted."

exec qemu-system-x86_64 \
  -name lumina-sovereign-vm \
  -machine q35 \
  "${acceleration[@]}" \
  -m "$memory_mib" \
  -smp "$vcpus" \
  -drive "file=$image,format=qcow2,if=virtio,cache=none,discard=unmap" \
  -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$ssh_port-:22" \
  -device virtio-rng-pci \
  -sandbox "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny" \
  -nographic \
  -no-reboot
