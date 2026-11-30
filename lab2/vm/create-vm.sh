#!/usr/bin/env bash
# Creates a Linux VM (Ubuntu Server 24.04, QEMU/KVM) for Lab 2.
# The host is the management machine; the VM is reachable over SSH (127.0.0.1:2222)
# and via the forwarded Lab 1 web proxy port (127.0.0.1:18080 -> VM:8080).
set -euo pipefail

VM_DIR="${VM_DIR:-$HOME/VMs/lab2-vm}"
KEY="$HOME/.ssh/lab2_vm"
VM_USER="${VM_USER:-maksfed}"
# Regional Ubuntu mirror: the main archive.ubuntu.com may be unreachable.
VM_MIRROR="${VM_MIRROR:-http://ua.archive.ubuntu.com/ubuntu}"
IMG_URL="https://cloud-images.ubuntu.com/releases/noble/release"
IMG="ubuntu-24.04-server-cloudimg-amd64.img"
HERE="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$VM_DIR"
cd "$VM_DIR"

if [ -f vm.pid ] && kill -0 "$(cat vm.pid)" 2>/dev/null; then
  echo "VM is running (PID $(cat vm.pid)); stop it first: vm/stop-vm.sh" >&2
  exit 1
fi

if [ ! -f "$IMG" ]; then
  curl -fL --progress-bar -o "$IMG" "$IMG_URL/$IMG"
fi
curl -fsSL -o SHA256SUMS "$IMG_URL/SHA256SUMS"
grep " \*\?$IMG\$" SHA256SUMS | sed 's/\*//' | sha256sum -c -

if [ ! -f "$KEY" ]; then
  ssh-keygen -t ed25519 -N "" -C "lab2-vm" -f "$KEY"
fi

sed -e "s|__PUBKEY__|$(cat "$KEY.pub")|" -e "s|__USER__|$VM_USER|g" -e "s|__MIRROR__|$VM_MIRROR|g" "$HERE/user-data.tpl" > user-data
printf 'instance-id: lab2-vm-%s\nlocal-hostname: lab2-vm\n' "$(date +%s)" > meta-data
genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data

rm -f disk.qcow2
qemu-img create -q -f qcow2 -F qcow2 -b "$IMG" disk.qcow2 20G

if ! grep -q '^Host lab2-vm$' "$HOME/.ssh/config" 2>/dev/null; then
  cat >> "$HOME/.ssh/config" <<CFG

# >>> lab2-vm (Lab 2)
Host lab2-vm
    HostName 127.0.0.1
    Port 2222
    User $VM_USER
    IdentityFile ~/.ssh/lab2_vm
    IdentitiesOnly yes
    StrictHostKeyChecking accept-new
# <<< lab2-vm
CFG
  chmod 600 "$HOME/.ssh/config"
else
  # Keep an existing lab2-vm block in sync with the VM user.
  sed -i "/^Host lab2-vm\$/,/^# <<< lab2-vm/ s/^\( *User \).*/\1$VM_USER/" "$HOME/.ssh/config"
fi
ssh-keygen -R '[127.0.0.1]:2222' >/dev/null 2>&1 || true

"$HERE/start-vm.sh"
echo "VM is being provisioned. The first boot with cloud-init (Docker installation) takes 2-4 min."
echo "Check: ssh lab2-vm 'cloud-init status --wait && docker info --format {{.ServerVersion}}'"
