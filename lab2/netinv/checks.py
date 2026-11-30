"""Network configuration checks and comparison of CLI and API results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from .model import Container, Snapshot

COMPARED_FIELDS = ("service", "name", "image", "state", "started_at", "networks", "ports")
PUBLISHED_SERVICES = ("proxy",)
VERDICT_STATE_CHANGED = "state changed between polls (fresh CLI and API data match)"
VERDICT_PROCESSING_ERROR = "difference persists - likely a processing error"


class Collector(Protocol):
    def inspect(self, container_id: str) -> Container | None: ...


@dataclass(frozen=True)
class Difference:
    id: str
    name: str
    field: str
    cli: Any
    api: Any


@dataclass
class Comparison:
    matched: list[str]
    only_cli: list[str]
    only_api: list[str]
    diffs: list[Difference]
    verdicts: dict[str, str] = field(default_factory=dict)

    @property
    def is_clean(self) -> bool:
        return not (self.diffs or self.only_cli or self.only_api)

    def ids_to_verify(self) -> list[str]:
        return sorted({d.id for d in self.diffs} | set(self.only_cli) | set(self.only_api))


def network_table(snapshot: Snapshot) -> dict[str, list[tuple[str, str]]]:
    table: dict[str, list[tuple[str, str]]] = {}
    for c in snapshot.containers:
        for network, ip in c.networks.items():
            table.setdefault(network, []).append((c.name, ip))
    return {network: sorted(members) for network, members in sorted(table.items())}


def port_policy(snapshot: Snapshot, allowed: tuple[str, ...] = PUBLISHED_SERVICES) -> list[str]:
    violations = [
        f"{c.name} (service {c.service}): published {', '.join(c.ports)}"
        for c in snapshot.containers
        if c.service not in allowed and c.ports
    ]
    for service in allowed:
        instances = [c for c in snapshot.containers if c.service == service]
        if not instances:
            violations.append(f"service {service}: container not found")
        violations.extend(
            f"{c.name} (service {service}): no host port binding"
            for c in instances
            if c.state == "running" and not c.ports
        )
    return violations


def compare(cli: Snapshot, api: Snapshot) -> Comparison:
    """Match by full ID; lists are sorted during normalization, so order does not matter."""
    by_cli, by_api = cli.by_id(), api.by_id()
    matched = sorted(by_cli.keys() & by_api.keys())
    diffs = [
        Difference(cid, by_cli[cid].name, name, getattr(by_cli[cid], name), getattr(by_api[cid], name))
        for cid in matched
        for name in COMPARED_FIELDS
        if getattr(by_cli[cid], name) != getattr(by_api[cid], name)
    ]
    return Comparison(
        matched=matched,
        only_cli=sorted(by_cli.keys() - by_api.keys()),
        only_api=sorted(by_api.keys() - by_cli.keys()),
        diffs=diffs,
    )


def verify_differences(comparison: Comparison, cli: Collector, api: Collector) -> dict[str, str]:
    """Re-query each differing container both ways: equal fresh data means the state changed."""
    return {
        cid: VERDICT_STATE_CHANGED if cli.inspect(cid) == api.inspect(cid) else VERDICT_PROCESSING_ERROR
        for cid in comparison.ids_to_verify()
    }
