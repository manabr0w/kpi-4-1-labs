"""Command execution on the node over SSH (Paramiko)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import paramiko

from . import sshconfig

DEFAULT_SSH_PORT = 22
CONNECT_TIMEOUT = 5
COMMAND_TIMEOUT = 10


def _first_identity(value: str | list[str] | None) -> str | None:
    if not value:
        return None
    first = value[0] if isinstance(value, list) else value
    return str(Path(first).expanduser())


class NodeUnreachableError(Exception):
    """No SSH connection to the node."""


@dataclass(frozen=True)
class CmdResult:
    rc: int
    out: str
    err: str


class CommandError(Exception):
    """The command on the node exited with a non-zero code."""

    def __init__(self, cmd: str, result: CmdResult) -> None:
        details = result.err.strip() or result.out.strip()
        super().__init__(f"command exited with code {result.rc}: {details}")
        self.cmd = cmd
        self.result = result


class SSHRunner:
    """Runs commands on a node whose address, port, user and key come from ~/.ssh/config."""

    def __init__(self, alias: str, port: int | None = None) -> None:
        options = sshconfig.lookup(alias)
        self.alias = alias
        self.hostname = options.get("hostname", alias)
        self.port = port or int(str(options.get("port", DEFAULT_SSH_PORT)))
        self.user = options.get("user")
        self.key_file = _first_identity(options.get("identityfile"))
        self._client: paramiko.SSHClient | None = None

    def connect(self) -> SSHRunner:
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        # Unknown host key -> refuse: protection against node spoofing (MITM).
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            client.connect(
                self.hostname,
                port=self.port,
                username=self.user,
                key_filename=self.key_file,
                look_for_keys=self.key_file is None,
                timeout=CONNECT_TIMEOUT,
                banner_timeout=CONNECT_TIMEOUT,
                auth_timeout=CONNECT_TIMEOUT,
            )
        except (OSError, paramiko.SSHException) as e:
            raise NodeUnreachableError(f"{self.alias} ({self.hostname}:{self.port}): {e}") from e
        self._client = client
        return self

    def run(self, cmd: str, check: bool = True) -> CmdResult:
        if self._client is None:
            self.connect()
        assert self._client is not None
        try:
            _, stdout, stderr = self._client.exec_command(cmd, timeout=COMMAND_TIMEOUT)
            result = CmdResult(
                out=stdout.read().decode(),
                err=stderr.read().decode(),
                rc=stdout.channel.recv_exit_status(),
            )
        except (TimeoutError, paramiko.SSHException) as e:
            raise NodeUnreachableError(f"{self.alias}: connection lost while running '{cmd}': {e}") from e
        if check and result.rc != 0:
            raise CommandError(cmd, result)
        return result

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> SSHRunner:
        return self.connect()

    def __exit__(self, *exc_info: object) -> None:
        self.close()
