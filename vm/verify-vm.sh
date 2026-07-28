#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 "$project_root/scripts/validate_vm_contract.py" \
  "$project_root/vm/lumina-vm.json" \
  "$project_root"
bash -n "$project_root/vm/build-image.sh"
bash -n "$project_root/vm/run-vm.sh"

if [[ "$#" -gt 1 ]]; then
  echo "Usage: $0 [LUMINA_IMAGE.qcow2]" >&2
  exit 64
fi
if [[ "$#" -eq 1 ]]; then
  qemu-img check "$(realpath -- "$1")"
fi

echo "Lumina VM contract and scripts verified."
