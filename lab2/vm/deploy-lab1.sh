#!/usr/bin/env bash
# Deploys the Lab 1 project inside the VM from the git repository.
set -euo pipefail
REPO="${REPO:-https://github.com/manabr0w/kpi-4-1-labs.git}"
ssh lab2-vm "set -e
  cloud-init status --wait >/dev/null
  if [ -d kpi-4-1-labs ]; then git -C kpi-4-1-labs pull -q; else git clone -q $REPO; fi
  cd kpi-4-1-labs/lab1
  docker compose up -d --build --wait
  docker compose ps"
