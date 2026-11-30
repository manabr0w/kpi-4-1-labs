"""Node connection settings from ~/.ssh/config."""

from __future__ import annotations

from pathlib import Path

import paramiko

SSH_CONFIG_PATH = Path.home() / ".ssh" / "config"


def lookup(alias: str) -> paramiko.SSHConfigDict:
    config = paramiko.SSHConfig()
    if SSH_CONFIG_PATH.exists():
        with SSH_CONFIG_PATH.open() as f:
            config.parse(f)
    return config.lookup(alias)
