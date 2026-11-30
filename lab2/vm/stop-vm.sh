#!/usr/bin/env bash
# Shuts the VM down gracefully (poweroff over SSH), forcibly if needed.
set -euo pipefail
VM_DIR="${VM_DIR:-$HOME/VMs/lab2-vm}"
running() { [ -f "$VM_DIR/vm.pid" ] && kill -0 "$(cat "$VM_DIR/vm.pid")" 2>/dev/null; }
running || { echo "VM is not running"; exit 0; }
ssh -o ConnectTimeout=5 lab2-vm 'sudo poweroff' >/dev/null 2>&1 || true
for _ in $(seq 1 30); do
  running || { echo "VM stopped"; exit 0; }
  sleep 1
done
kill "$(cat "$VM_DIR/vm.pid")"
echo "VM killed"
