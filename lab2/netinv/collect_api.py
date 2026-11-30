"""Collection via Docker Engine API (Docker SDK for Python) over SSH."""

from __future__ import annotations

import docker
import paramiko
from docker.errors import NotFound
from docker.models.containers import Container as DockerContainer

from . import sshconfig
from .model import LABEL_PROJECT, LABEL_SERVICE, Container, Snapshot, port_binding
from .sshcli import NodeUnreachableError

API_TIMEOUT = 10


def connect(alias: str) -> docker.DockerClient:
    # The SDK appends port 22 to ssh://<host> and ignores Port from ~/.ssh/config.
    port = sshconfig.lookup(alias).get("port", "22")
    try:
        return docker.DockerClient(base_url=f"ssh://{alias}:{port}", timeout=API_TIMEOUT)
    except (OSError, paramiko.SSHException) as e:
        raise NodeUnreachableError(f"{alias} (Docker API over SSH, port {port}): {e}") from e


def project_containers(client: docker.DockerClient, project: str) -> list[DockerContainer]:
    return client.containers.list(all=True, filters={"label": f"{LABEL_PROJECT}={project}"})


def service_name(container: DockerContainer) -> str:
    return container.labels.get(LABEL_SERVICE, container.name)


def to_container(container: DockerContainer) -> Container:
    attrs = container.attrs
    settings = attrs["NetworkSettings"]
    networks = {name: net.get("IPAddress") or "" for name, net in (settings["Networks"] or {}).items()}
    ports = [
        port_binding(container_port, binding["HostIp"], binding["HostPort"])
        for container_port, bindings in (settings["Ports"] or {}).items()
        for binding in bindings or []
    ]
    return Container.create(
        service=container.labels.get(LABEL_SERVICE, ""),
        container_id=container.id,
        name=container.name,
        image=attrs["Config"]["Image"],
        state=attrs["State"]["Status"],
        started_at=attrs["State"]["StartedAt"],
        networks=networks,
        ports=ports,
    )


class ApiCollector:
    """Builds a snapshot from `containers.list()` and `container.attrs`."""

    source = "api"

    def __init__(self, client: docker.DockerClient) -> None:
        self._client = client

    def collect(self, project: str) -> Snapshot:
        host = self._client.info()["Name"]
        containers = [to_container(c) for c in project_containers(self._client, project)]
        return Snapshot.create(self.source, host, project, containers)

    def inspect(self, container_id: str) -> Container | None:
        try:
            return to_container(self._client.containers.get(container_id))
        except NotFound:
            return None
