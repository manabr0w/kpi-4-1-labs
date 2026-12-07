"""Periodic monitoring: container states via Docker SDK plus an HTTP request through the proxy.

A failure of SSH or Docker Engine does not stop the loop: the check is written to monitoring.csv
with node=ssh_down / docker_down, and the Docker API connection is re-established on the next check.
"""

from __future__ import annotations

import contextlib
import csv
import time
from itertools import count as counter
from pathlib import Path
from typing import TextIO

import docker
import paramiko
import requests
from docker.errors import DockerException, NotFound
from docker.models.containers import Container as DockerContainer

from . import collect_api, httpcheck
from .collect_api import project_containers, service_name
from .model import now_iso
from .output import CSV_ENCODING
from .sshcli import NodeUnreachableError, SSHRunner

DETAILS_LIMIT = 120
UNKNOWN_STATE = "unknown"
# Everything that can be raised when the SSH channel or Docker Engine on the node goes away.
NODE_ERRORS = (
    NodeUnreachableError,
    DockerException,
    requests.RequestException,
    paramiko.SSHException,
    OSError,
    EOFError,
)


def _short(text: object) -> str:
    return " ".join(str(text).split())[:DETAILS_LIMIT]


def _details(result: httpcheck.HttpResult) -> str:
    if result.error:
        return _short(result.error)
    if "visits" in result.json:
        return f"visits={result.json['visits']}"
    if result.json:
        return str(result.json.get("error", ""))
    return _short(result.body)


def diagnose(alias: str) -> tuple[str, str]:
    """Which layer failed: a separate SSH connection (Paramiko) plus `docker info` on the node."""
    try:
        with SSHRunner(alias) as ssh:
            result = ssh.run("docker info --format '{{.ServerVersion}}'", check=False)
    except NodeUnreachableError as e:
        return "ssh_down", _short(e)
    if result.rc != 0:
        return "docker_down", _short(result.err or result.out)
    return "api_error", ""


class Watcher:
    """Docker API connection that survives node failures: it is dropped on error and reopened later."""

    def __init__(self, alias: str, project: str) -> None:
        self.alias = alias
        self.project = project
        self._client: docker.DockerClient | None = None
        self._containers: dict[str, DockerContainer] = {}

    def services(self) -> list[str]:
        self._ensure()
        return sorted(self._containers)

    def states(self, services: list[str]) -> tuple[list[str], str, str]:
        """Returns (states, node status, error details)."""
        try:
            self._ensure()
            return [self._state(s) for s in services], "ok", ""
        except NODE_ERRORS as e:
            self.close()
            node, reason = diagnose(self.alias)
            return [UNKNOWN_STATE] * len(services), node, reason or f"{type(e).__name__}: {_short(e)}"

    def close(self) -> None:
        if self._client is not None:
            with contextlib.suppress(*NODE_ERRORS):
                self._client.close()
        self._client = None
        self._containers = {}

    def _ensure(self) -> None:
        if self._client is None:
            self._client = collect_api.connect(self.alias)
            self._containers = {service_name(c): c for c in project_containers(self._client, self.project)}

    def _state(self, service: str) -> str:
        container = self._containers.get(service)
        if container is None:
            return "removed"
        try:
            container.reload()
        except NotFound:
            return "removed"
        return str(container.attrs["State"]["Status"])


def _open(path: Path, header: list[str]) -> tuple[TextIO, bool]:
    """Append to monitoring.csv; start a new file if it is missing or has a different header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            if next(csv.reader(f), None) == header:
                return path.open("a", newline="", encoding="utf-8"), False
    return path.open("w", newline="", encoding=CSV_ENCODING), True


def run(
    alias: str,
    project: str,
    url: str,
    path: Path,
    interval: float,
    count: int | None,
    timeout: float,
) -> None:
    watcher = Watcher(alias, project)
    try:
        services = watcher.services()
        header = ["time", *(f"{s}_state" for s in services), "node", "http_status", "response_s", "details"]
        f, is_new = _open(path, header)
        with f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(header)
            print("  ".join(header))
            for n in counter(1):
                started = time.monotonic()
                checked_at = now_iso()
                states, node, reason = watcher.states(services)
                result = httpcheck.probe(url, timeout)
                status = result.status if result.status is not None else "ERR"
                elapsed = result.elapsed if result.elapsed is not None else ""
                details = _details(result)
                if node != "ok":
                    details = f"{node}: {reason} | http: {details}"
                row = [checked_at, *states, node, status, elapsed, details]
                writer.writerow(row)
                f.flush()
                print("  ".join(str(value) for value in row), flush=True)
                if count is not None and n >= count:
                    break
                time.sleep(max(0.0, interval - (time.monotonic() - started)))
    finally:
        watcher.close()
