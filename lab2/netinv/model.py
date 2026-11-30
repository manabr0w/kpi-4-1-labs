"""Normalized inventory model shared by the CLI and API collectors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

LABEL_PROJECT = "com.docker.compose.project"
LABEL_SERVICE = "com.docker.compose.service"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ZERO_TIME_PREFIX = "0001-01-01"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def normalize_time(value: str | None) -> str | None:
    """Drop Docker's nanoseconds, which datetime cannot parse: '...:02.123456789Z' -> '...:02Z'."""
    if not value or value.startswith(ZERO_TIME_PREFIX):
        return None
    seconds = value.split(".")[0].rstrip("Z")
    return datetime.fromisoformat(seconds).replace(tzinfo=timezone.utc).strftime(TIME_FORMAT)


def port_binding(container_port: str, host_ip: str, host_port: str) -> str:
    """Same format as `docker port`: '80/tcp -> 0.0.0.0:8080', IPv6 in brackets."""
    ip = f"[{host_ip}]" if ":" in host_ip else host_ip
    return f"{container_port} -> {ip}:{host_port}"


@dataclass(frozen=True)
class Container:
    service: str
    id: str
    name: str
    image: str
    state: str
    started_at: str | None
    networks: dict[str, str]
    ports: list[str]

    @classmethod
    def create(
        cls,
        *,
        service: str,
        container_id: str,
        name: str,
        image: str,
        state: str,
        started_at: str | None,
        networks: dict[str, str],
        ports: list[str],
    ) -> Container:
        return cls(
            service=service,
            id=container_id,
            name=name.lstrip("/"),
            image=image,
            state=state,
            started_at=normalize_time(started_at),
            networks=dict(sorted(networks.items())),
            ports=sorted(set(ports)),
        )


@dataclass(frozen=True)
class Snapshot:
    source: str
    host: str
    project: str
    collected_at: str
    containers: list[Container]

    @classmethod
    def create(cls, source: str, host: str, project: str, containers: list[Container]) -> Snapshot:
        ordered = sorted(containers, key=lambda c: (c.service, c.name))
        return cls(source, host, project, now_iso(), ordered)

    def by_id(self) -> dict[str, Container]:
        return {c.id: c for c in self.containers}
