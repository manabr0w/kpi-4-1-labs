#!/usr/bin/env bash
# Starts the VM in the background. Host ports: 2222 -> SSH, 18080 -> Lab 1 web proxy in the VM.
set -euo pipefail
VM_DIR="${VM_DIR:-$HOME/VMs/lab2-vm}"
cd "$VM_DIR"
if [ -f vm.pid ] && kill -0 "$(cat vm.pid)" 2>/dev/null; then
  echo "VM is already running (PID $(cat vm.pid))"
  exit 0
fi
qemu-system-x86_64 \
  -name lab2-vm -machine q35,accel=kvm -cpu host -smp 2 -m 2048 \
  -drive file=disk.qcow2,if=virtio,format=qcow2 \
  -drive file=seed.iso,if=virtio,format=raw,readonly=on \
  -netdev user,id=n0,hostname=lab2-vm,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:18080-:8080 \
  -device virtio-net-pci,netdev=n0 \
  -display none -serial file:console.log \
  -daemonize -pidfile vm.pid
echo "VM started (PID $(cat vm.pid)). SSH: ssh lab2-vm   Lab 1 web proxy: http://127.0.0.1:18080/"
