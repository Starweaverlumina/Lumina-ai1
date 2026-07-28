#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $0 BASE_IMAGE.qcow2 OUTPUT_IMAGE.qcow2 SSH_PUBLIC_KEY" >&2
  echo "Builds a new standalone Lumina VM image; it never overwrites an output." >&2
}

if [[ "$#" -ne 3 ]]; then
  usage
  exit 64
fi

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
base_image="$(realpath -m -- "$1")"
output_image="$(realpath -m -- "$2")"
ssh_public_key="$(realpath -m -- "$3")"
disk_size="${LUMINA_VM_DISK_SIZE:-64G}"

for command_name in git qemu-img virt-customize realpath; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "Missing required command: $command_name" >&2
    exit 69
  fi
done

if [[ ! -f "$base_image" ]]; then
  echo "Base image is not a regular file: $base_image" >&2
  exit 66
fi
if [[ ! -f "$ssh_public_key" ]]; then
  echo "SSH public key is not a regular file: $ssh_public_key" >&2
  exit 66
fi
if [[ "$base_image" == "$output_image" ]]; then
  echo "Output must be different from the base image." >&2
  exit 64
fi
if [[ -e "$output_image" ]]; then
  echo "Refusing to overwrite existing output: $output_image" >&2
  exit 73
fi
if [[ ! "$disk_size" =~ ^[1-9][0-9]*[GM]$ ]]; then
  echo "LUMINA_VM_DISK_SIZE must look like 64G or 8192M." >&2
  exit 64
fi
if ! head -n 1 "$ssh_public_key" | grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) '; then
  echo "SSH_PUBLIC_KEY does not contain a supported public key." >&2
  exit 65
fi

output_parent="$(dirname -- "$output_image")"
mkdir -p -- "$output_parent"
temporary_directory="$(mktemp -d)"
cleanup() {
  rm -rf -- "$temporary_directory"
  if [[ "${build_complete:-0}" != "1" && -f "$output_image" ]]; then
    rm -f -- "$output_image"
  fi
}
trap cleanup EXIT

source_archive="$temporary_directory/lumina-source.tar"
git -C "$project_root" archive --format=tar --output="$source_archive" HEAD

echo "Creating standalone qcow2 disk..."
qemu-img convert -p -O qcow2 "$base_image" "$output_image"
qemu-img resize "$output_image" "$disk_size"

echo "Installing Lumina, SSH policy, and systemd services..."
virt-customize \
  --add "$output_image" \
  --hostname lumina \
  --root-password disabled \
  --install python3,python3-venv,openssh-server,ca-certificates,cloud-guest-utils \
  --run-command 'id -u lumina >/dev/null 2>&1 || useradd --create-home --home-dir /var/lib/lumina --shell /bin/bash lumina' \
  --mkdir /opt/lumina \
  --mkdir /etc/lumina \
  --mkdir /srv/lumina-workspace \
  --upload "$source_archive:/tmp/lumina-source.tar" \
  --upload "$project_root/vm/config/lumina.env:/etc/lumina/lumina.env" \
  --upload "$project_root/vm/config/90-lumina-sshd.conf:/etc/ssh/sshd_config.d/90-lumina.conf" \
  --upload "$project_root/vm/bin/lumina:/usr/local/bin/lumina" \
  --upload "$project_root/vm/systemd/lumina.service:/etc/systemd/system/lumina.service" \
  --upload "$project_root/vm/systemd/lumina-health.service:/etc/systemd/system/lumina-health.service" \
  --upload "$project_root/vm/systemd/lumina-health.timer:/etc/systemd/system/lumina-health.timer" \
  --upload "$project_root/vm/systemd/lumina-backup.service:/etc/systemd/system/lumina-backup.service" \
  --upload "$project_root/vm/systemd/lumina-backup.timer:/etc/systemd/system/lumina-backup.timer" \
  --run-command 'tar --extract --file /tmp/lumina-source.tar --directory /opt/lumina' \
  --run-command 'rm -f /tmp/lumina-source.tar' \
  --run-command 'chown -R root:root /opt/lumina /etc/lumina /etc/systemd/system/lumina*.service /etc/systemd/system/lumina*.timer' \
  --run-command 'chown -R lumina:lumina /var/lib/lumina /srv/lumina-workspace' \
  --run-command 'chmod 0600 /etc/lumina/lumina.env' \
  --run-command 'chmod 0755 /usr/local/bin/lumina' \
  --run-command 'chmod 0644 /etc/ssh/sshd_config.d/90-lumina.conf /etc/systemd/system/lumina*.service /etc/systemd/system/lumina*.timer' \
  --ssh-inject "lumina:file:$ssh_public_key" \
  --run-command 'systemctl enable ssh.service lumina.service lumina-health.timer lumina-backup.timer' \
  --selinux-relabel

qemu-img check "$output_image"
build_complete=1
echo "Lumina VM image created: $output_image"
echo "Boot it with: $project_root/vm/run-vm.sh $output_image"
