"""Collection via Docker CLI: commands run over SSH and their text output is parsed."""

from __future__ import annotations

import ipaddress
import shlex

from .model import LABEL_PROJECT, Container, Snapshot
from .sshcli import SSHRunner

PS_FORMAT = "'{{.ID}} {{.Image}} {{.State}}'"
DETAILS_FORMAT = "'{{index .Config.Labels \"com.docker.compose.service\"}} {{.State.StartedAt}} {{.Name}}'"
NETWORKS_FORMAT = (
    "'{{range $name, $network := .NetworkSettings.Networks}}{{println $name $network.IPAddress}}{{end}}'"
)
STATE_IMAGE_FORMAT = "'{{.State.Status}} {{.Config.Image}}'"


def _ip_or_empty(value: str) -> str:
    # Docker 29 prints "invalid IP" for a stopped container, the API returns "".
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return ""


class CliCollector:
    """Builds a snapshot from `docker ps`, `docker inspect --format` and `docker port`."""

    source = "cli"

    def __init__(self, ssh: SSHRunner) -> None:
        self._ssh = ssh

    def collect(self, project: str) -> Snapshot:
        host = self._run("hostname").strip()
        containers = [self._container(cid, image, state) for cid, image, state in self._list(project)]
        return Snapshot.create(self.source, host, project, containers)

    def inspect(self, container_id: str) -> Container | None:
        result = self._ssh.run(f"docker inspect --format {STATE_IMAGE_FORMAT} {container_id}", check=False)
        if result.rc != 0:
            return None
        state, image = result.out.split()
        return self._container(container_id, image, state)

    def _run(self, cmd: str) -> str:
        return self._ssh.run(cmd).out

    def _list(self, project: str) -> list[tuple[str, str, str]]:
        label = shlex.quote(f"{LABEL_PROJECT}={project}")
        out = self._run(f"docker ps -a --no-trunc --filter label={label} --format {PS_FORMAT}")
        rows = []
        for line in out.splitlines():
            cid, image, state = line.split()
            rows.append((cid, image, state))
        return rows

    def _container(self, cid: str, image: str, state: str) -> Container:
        service, started_at, name = self._run(f"docker inspect --format {DETAILS_FORMAT} {cid}").split()
        return Container.create(
            service=service,
            container_id=cid,
            name=name,
            image=image,
            state=state,
            started_at=started_at,
            networks=self._networks(cid),
            ports=self._ports(cid),
        )

    def _networks(self, cid: str) -> dict[str, str]:
        networks = {}
        for line in self._run(f"docker inspect --format {NETWORKS_FORMAT} {cid}").splitlines():
            parts = line.split()
            if parts:
                networks[parts[0]] = _ip_or_empty(parts[1] if len(parts) > 1 else "")
        return networks

    def _ports(self, cid: str) -> list[str]:
        return [line.strip() for line in self._run(f"docker port {cid}").splitlines() if "->" in line]
