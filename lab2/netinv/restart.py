"""Service restart check: the container keeps its ID, State.StartedAt is updated, HTTP works again."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime

import docker
from docker.models.containers import Container as DockerContainer

from . import httpcheck
from .collect_api import project_containers, service_name
from .model import TIME_FORMAT, normalize_time
from .sshcli import SSHRunner

HTTP_ATTEMPTS = 10
HTTP_PAUSE = 1.0


@dataclass(frozen=True)
class Point:
    """One reading of the container before or after the restart."""

    container_id: str
    state: str
    started_api: str
    started_cli: str


@dataclass(frozen=True)
class Outcome:
    service: str
    command: str
    duration_s: float
    before: Point
    after: Point
    http_attempts: list[httpcheck.HttpResult]
    checks: list[tuple[str, bool, str]]

    @property
    def ok(self) -> bool:
        return all(ok for _, ok, _ in self.checks)


def _find(client: docker.DockerClient, project: str, service: str) -> DockerContainer:
    found = [c for c in project_containers(client, project) if service_name(c) == service]
    if len(found) != 1:
        raise ValueError(
            f"expected one container of service '{service}' in project '{project}', found {len(found)}"
        )
    return found[0]


def _read(ssh: SSHRunner, container: DockerContainer) -> Point:
    container.reload()
    cli = ssh.run(f"docker inspect --format '{{{{.State.StartedAt}}}}' {container.id}").out.strip()
    return Point(container.id, container.attrs["State"]["Status"], container.attrs["State"]["StartedAt"], cli)


def _seconds(value: str) -> datetime:
    return datetime.strptime(normalize_time(value) or "", TIME_FORMAT)


def _http_until_ok(url: str, timeout: float) -> list[httpcheck.HttpResult]:
    attempts = []
    for _ in range(HTTP_ATTEMPTS):
        attempts.append(httpcheck.probe(url, timeout))
        if attempts[-1].ok:
            break
        time.sleep(HTTP_PAUSE)
    return attempts


def run(
    ssh: SSHRunner, client: docker.DockerClient, project: str, service: str, url: str, timeout: float
) -> Outcome:
    container = _find(client, project, service)
    before = _read(ssh, container)
    command = f"docker compose -p {project} restart {service}"
    started = time.monotonic()
    ssh.run(command)
    duration = round(time.monotonic() - started, 1)
    after = _read(ssh, _find(client, project, service))
    attempts = _http_until_ok(url, timeout)
    delta = (_seconds(after.started_api) - _seconds(before.started_api)).total_seconds()
    checks = [
        (
            "same container (restart, not re-create)",
            after.container_id == before.container_id,
            after.container_id[:12],
        ),
        ("State.StartedAt updated", delta > 0, f"+{delta:.0f} s"),
        ("StartedAt CLI = API", after.started_cli == after.started_api, after.started_cli),
        ("state after restart", after.state == "running", after.state),
        (
            "HTTP via proxy after restart",
            attempts[-1].ok,
            f"status {attempts[-1].status or 'ERR'}, attempt {len(attempts)}",
        ),
    ]
    return Outcome(service, command, duration, before, after, attempts, checks)
