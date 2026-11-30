"""Periodic monitoring: container states via Docker SDK plus an HTTP request through the proxy."""

from __future__ import annotations

import csv
import time
from itertools import count as counter
from pathlib import Path

import docker
from docker.errors import NotFound
from docker.models.containers import Container as DockerContainer

from . import httpcheck
from .collect_api import project_containers, service_name
from .model import now_iso
from .output import CSV_ENCODING

DETAILS_LIMIT = 120


def _state(container: DockerContainer) -> str:
    try:
        container.reload()
    except NotFound:
        return "removed"
    return container.attrs["State"]["Status"]


def _details(result: httpcheck.HttpResult) -> str:
    if result.error:
        return result.error[:DETAILS_LIMIT]
    if "visits" in result.json:
        return f"visits={result.json['visits']}"
    if result.json:
        return str(result.json.get("error", ""))
    return str(result.body)[:DETAILS_LIMIT]


def run(
    client: docker.DockerClient,
    project: str,
    url: str,
    path: Path,
    interval: float,
    count: int | None,
    timeout: float,
) -> None:
    containers = sorted(project_containers(client, project), key=service_name)
    states_header = [f"{service_name(c)}_state" for c in containers]
    header = ["time", *states_header, "http_status", "response_s", "details"]
    is_new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding=CSV_ENCODING if is_new else "utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(header)
        print("  ".join(header))
        for n in counter(1):
            started = time.monotonic()
            checked_at = now_iso()
            states = [_state(c) for c in containers]
            result = httpcheck.probe(url, timeout)
            status = result.status if result.status is not None else "ERR"
            elapsed = result.elapsed if result.elapsed is not None else ""
            row = [checked_at, *states, status, elapsed, _details(result)]
            writer.writerow(row)
            f.flush()
            print("  ".join(str(value) for value in row), flush=True)
            if count is not None and n >= count:
                break
            time.sleep(max(0.0, interval - (time.monotonic() - started)))
