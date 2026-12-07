#!/usr/bin/env python3
"""Lab 2: inventory and verification of the Lab 1 container network over SSH, Docker CLI and Docker API."""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import sys
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from docker.errors import DockerException

from netinv import checks, collect_api, httpcheck, model, monitor, output, restart
from netinv.collect_cli import CliCollector
from netinv.sshcli import CommandError, NodeUnreachableError, SSHRunner

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_UNREACHABLE = 2
CHECKED_FIELDS = ("state", "networks", "ports")
DOCKER_INFO_FORMAT = (
    "'{{.Name}} | Docker Engine {{.ServerVersion}} | {{.OperatingSystem}} | "
    "containers: {{.Containers}}, running: {{.ContainersRunning}}'"
)
CLI_TITLE = "2. Collection via Docker CLI (Paramiko, text output)"
API_TITLE = "3. Collection via Docker Engine API (Docker SDK for Python over SSH)"
COMPOSE_PS_FORMAT = "'table {{.Name}}\\t{{.Service}}\\t{{.State}}\\t{{.Ports}}'"


class Report:
    """Rows of report.csv: one row per check."""

    HEADER = ("category", "check", "object", "status", "details")

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str, object]] = []

    def add(self, category: str, check: str, obj: str, ok: bool | str, details: object = "") -> None:
        status = ok if isinstance(ok, str) else ("OK" if ok else "FAIL")
        self.rows.append((category, check, obj, status, details))

    @property
    def problems(self) -> int:
        return sum(1 for row in self.rows if row[3] in ("FAIL", "DIFF"))


def print_snapshot(snapshot: model.Snapshot) -> None:
    output.table(
        ("service", "name", "id", "image", "state", "started_at", "networks", "ports"),
        [
            (
                c.service,
                c.name,
                c.id[:12] + "…",
                c.image.split("@")[0],
                c.state,
                c.started_at,
                ", ".join(f"{n}={ip}" for n, ip in c.networks.items()),
                ", ".join(c.ports) or "-",
            )
            for c in snapshot.containers
        ],
    )


def step_node(ssh: SSHRunner, args: argparse.Namespace, report: Report) -> None:
    output.title(f"1. SSH access to node {args.ssh_host}, Docker Engine and Lab 1 services check")
    info = ssh.run(f"docker info --format {DOCKER_INFO_FORMAT}").out.strip()
    compose = ssh.run("docker compose version --short").out.strip()
    print(f"{info} | Docker Compose {compose}")
    print(ssh.run(f"docker compose -p {args.project} ps --format {COMPOSE_PS_FORMAT}").out.rstrip())
    report.add("ssh", "connection and docker info", args.ssh_host, True, f"{info} | Compose {compose}")


def step_collect(
    title: str, collector: CliCollector | collect_api.ApiCollector, args: argparse.Namespace, report: Report
) -> model.Snapshot:
    output.title(title)
    snapshot = collector.collect(args.project)
    print_snapshot(snapshot)
    report.add(
        "inventory",
        f"containers ({collector.source.upper()})",
        args.project,
        bool(snapshot.containers),
        len(snapshot.containers),
    )
    return snapshot


def step_structure(cli: model.Snapshot, api: model.Snapshot) -> None:
    output.title("4. Inventory: common normalized structure for CLI and API")
    print(
        f"snapshot: host={api.host}, project={api.project}, collected_at CLI={cli.collected_at}, "
        f"API={api.collected_at}, containers: {len(api.containers)}"
    )
    sample = next((c for c in api.containers if c.service == "proxy"), None)
    if sample:
        print("sample container record:")
        print(json.dumps(asdict(sample), indent=2))


def step_network(
    api: model.Snapshot, args: argparse.Namespace, report: Report
) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    output.title("5. Network configuration")
    networks = checks.network_table(api)
    members = {n: [f"{name} {ip}" for name, ip in m] for n, m in networks.items()}
    output.table(("network", "attached containers (IP)"), [(n, ", ".join(m)) for n, m in members.items()])
    for network, names in members.items():
        report.add("network", "network -> containers", network, "INFO", "; ".join(names))
    violations = checks.port_policy(api)
    if violations:
        print("Port publishing: VIOLATIONS")
        for violation in violations:
            print(f"  - {violation}")
    else:
        print("Port publishing: meets requirements (only the web proxy is bound to a host port)")
    report.add(
        "policy",
        "host port published by proxy only",
        args.project,
        not violations,
        "; ".join(violations) or "meets requirements",
    )
    return networks, violations


def step_http(api: model.Snapshot, args: argparse.Namespace, report: Report) -> httpcheck.ChainResult:
    output.title(f"6. HTTP check through the web proxy {args.proxy_url}")
    app_ids = [c.id for c in api.containers if c.service == "app"]
    chain = httpcheck.check_chain(args.proxy_url, app_ids, args.timeout)
    for i, r in enumerate(chain.requests, 1):
        shown = r.error or r.body
        elapsed = f"{r.elapsed} s" if r.elapsed is not None else "-"
        print(f"request {i}: status {r.status or '-'}, time {elapsed}, body {shown}")
        report.add(
            "http",
            f"request {i}",
            args.proxy_url,
            r.ok,
            f"status={r.status or '-'} elapsed={elapsed} body={shown}",
        )
    print(
        f"proxy -> app: {'yes' if chain.proxy_to_app else 'no'} "
        "(container ID in the response belongs to the app service)"
    )
    print(f"app -> db: {'yes' if chain.app_to_db else 'no'} (visits counter increased by 1)")
    report.add(
        "http",
        "chain proxy -> app -> db",
        args.proxy_url,
        chain.ok,
        f"proxy->app={chain.proxy_to_app} app->db={chain.app_to_db}",
    )
    return chain


def step_compare(
    cli: model.Snapshot,
    api: model.Snapshot,
    collectors: tuple[CliCollector, collect_api.ApiCollector],
    args: argparse.Namespace,
    report: Report,
) -> checks.Comparison:
    output.title("7. CLI vs API comparison (matched by full ID)")
    cmp = checks.compare(cli, api)
    print(
        f"matched containers: {len(cmp.matched)}, CLI only: {len(cmp.only_cli)}, "
        f"API only: {len(cmp.only_api)}, field differences: {len(cmp.diffs)}"
    )
    report.add(
        "compare",
        "container set",
        args.project,
        "DIFF" if cmp.only_cli or cmp.only_api else "OK",
        f"matched {len(cmp.matched)}, CLI only {len(cmp.only_cli)}, API only {len(cmp.only_api)}",
    )
    names = cli.by_id()
    differing = {(d.id, d.field) for d in cmp.diffs}
    for cid in sorted(cmp.matched, key=lambda i: names[i].name):
        for name in CHECKED_FIELDS:
            same = (cid, name) not in differing
            status, details = ("OK", "CLI = API") if same else ("DIFF", "")
            report.add("compare", name, names[cid].name, status, details)
    if cmp.is_clean:
        print("CLI and API results match: container set, states, networks and published ports are identical.")
        return cmp
    cmp.verdicts = checks.verify_differences(cmp, *collectors)
    for d in cmp.diffs:
        print(f"  DIFFERENCE {d.name}.{d.field}: CLI={d.cli}  API={d.api}")
        print(f"    verification: {cmp.verdicts[d.id]}")
        report.add(
            "compare",
            f"difference {d.field}",
            d.name,
            "DIFF",
            f"CLI={d.cli} API={d.api} -> {cmp.verdicts[d.id]}",
        )
    for cid in cmp.only_cli + cmp.only_api:
        source = "CLI" if cid in cmp.only_cli else "API"
        print(f"  container {cid[:12]} exists only in {source}: {cmp.verdicts[cid]}")
        report.add("compare", f"only in {source}", cid[:12], "DIFF", cmp.verdicts[cid])
    return cmp


def cmd_exec(args: argparse.Namespace) -> int:
    with SSHRunner(args.ssh_host, port=args.ssh_port) as ssh:
        result = ssh.run(args.command, check=False)
    print(f"node: {args.ssh_host}   command: {args.command}   exit code: {result.rc}")
    if result.out:
        print("--- stdout ---\n" + result.out.rstrip())
    if result.err:
        print("--- stderr ---\n" + result.err.rstrip())
    print("[OK] command succeeded" if result.rc == 0 else "[COMMAND ERROR] non-zero exit code")
    return EXIT_OK if result.rc == 0 else EXIT_FAILED


def cmd_inventory(args: argparse.Namespace) -> int:
    report = Report()
    output.title("Management machine environment")
    print(
        f"Python {platform.python_version()}  docker (SDK) {version('docker')}  "
        f"paramiko {version('paramiko')}  requests {version('requests')}"
    )
    with SSHRunner(args.ssh_host) as ssh:
        step_node(ssh, args, report)
        cli_collector = CliCollector(ssh)
        cli = step_collect(CLI_TITLE, cli_collector, args, report)
        if args.pause_between:
            print(f"\n... pausing {args.pause_between} s between CLI and API polls")
            time.sleep(args.pause_between)
        client = collect_api.connect(args.ssh_host)
        try:
            api_collector = collect_api.ApiCollector(client)
            api = step_collect(API_TITLE, api_collector, args, report)
            step_structure(cli, api)
            networks, violations = step_network(api, args, report)
            chain = step_http(api, args, report)
            cmp = step_compare(cli, api, (cli_collector, api_collector), args, report)
        finally:
            client.close()

    output.title("8. Saving results")
    inventory = {
        "host": api.host,
        "project": args.project,
        "collected_at": model.now_iso(),
        "cli": asdict(cli),
        "api": asdict(api),
        "network_table": {n: [{"name": name, "ip": ip} for name, ip in m] for n, m in networks.items()},
        "port_policy": {
            "status": "violations" if violations else "meets requirements",
            "violations": violations,
        },
        "http": asdict(chain),
        "comparison": asdict(cmp),
    }
    out = Path(args.out)
    output.save_json(out / "inventory.json", inventory)
    output.save_csv(out / "report.csv", Report.HEADER, report.rows)
    print(f"saved: {out / 'inventory.json'}, {out / 'report.csv'}")
    print(f"\nSUMMARY: {f'problems found: {report.problems}' if report.problems else 'all checks passed'}")
    return EXIT_FAILED if report.problems else EXIT_OK


def cmd_monitor(args: argparse.Namespace) -> int:
    path = Path(args.out) / "monitoring.csv"
    print(
        f"Monitoring project {args.project} on {args.ssh_host}: "
        f"every {args.interval} s -> {path} (Ctrl+C to stop)"
    )
    try:
        monitor.run(
            args.ssh_host, args.project, args.proxy_url, path, args.interval, args.count, args.timeout
        )
    except KeyboardInterrupt:
        print("\nMonitoring stopped.")
    return EXIT_OK


def cmd_restart(args: argparse.Namespace) -> int:
    output.title(f"Restart of service '{args.service}' (project {args.project}) and State.StartedAt check")
    with SSHRunner(args.ssh_host) as ssh:
        client = collect_api.connect(args.ssh_host)
        try:
            result = restart.run(ssh, client, args.project, args.service, args.proxy_url, args.timeout)
        finally:
            client.close()
    print(f"command over SSH: {result.command}  ({result.duration_s} s)")
    output.table(
        ("field", "before restart", "after restart"),
        [
            ("container ID", result.before.container_id[:12], result.after.container_id[:12]),
            ("State.Status", result.before.state, result.after.state),
            ("State.StartedAt (API)", result.before.started_api, result.after.started_api),
            ("State.StartedAt (CLI)", result.before.started_cli, result.after.started_cli),
        ],
    )
    for i, r in enumerate(result.http_attempts, 1):
        body = " ".join(str(r.error or r.body).split())[:80]
        print(f"HTTP after restart, attempt {i}: status {r.status or 'ERR'}, body {body}")
    print()
    output.table(
        ("check", "result", "details"), [(n, "OK" if ok else "FAIL", d) for n, ok, d in result.checks]
    )
    path = Path(args.out) / "restart-check.json"
    output.save_json(path, asdict(result) | {"ok": result.ok})
    print(f"\nsaved: {path}")
    print(f"SUMMARY: {'restart verified' if result.ok else 'restart check FAILED'}")
    return EXIT_OK if result.ok else EXIT_FAILED


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument(
        "--ssh-host",
        default=os.getenv("LAB2_SSH_HOST", "lab2-vm"),
        help="node alias from ~/.ssh/config (default: lab2-vm)",
    )
    p.add_argument(
        "--ssh-port",
        type=int,
        default=None,
        help="override the SSH port from ~/.ssh/config (to test an unreachable node)",
    )
    p.add_argument("--project", default="lab1", help="Lab 1 Compose project name (default: lab1)")
    p.add_argument(
        "--proxy-url",
        default=os.getenv("LAB2_PROXY_URL", "http://127.0.0.1:18080/"),
        help="Lab 1 web proxy URL (default: http://127.0.0.1:18080/)",
    )
    p.add_argument("--out", default="results", help="output directory (default: results)")
    p.add_argument("--timeout", type=float, default=5, help="HTTP request timeout, s (default: 5)")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("exec", help="run a command on the node over SSH")
    e.add_argument("command")
    e.set_defaults(func=cmd_exec)

    i = sub.add_parser("inventory", help="inventory, checks, CLI/API comparison, report")
    i.add_argument(
        "--pause-between",
        type=float,
        default=0,
        help="pause between CLI and API polls, s (to demonstrate differences)",
    )
    i.set_defaults(func=cmd_inventory)

    m = sub.add_parser("monitor", help="periodic monitoring (monitoring.csv)")
    m.add_argument("--interval", type=float, default=10, help="polling interval, s (default: 10)")
    m.add_argument("--count", type=int, default=None, help="number of checks (default: until Ctrl+C)")
    m.set_defaults(func=cmd_monitor)

    r = sub.add_parser("restart-check", help="restart a service and verify that State.StartedAt is updated")
    r.add_argument("--service", default="app", help="Compose service to restart (default: app)")
    r.set_defaults(func=cmd_restart)
    return p.parse_args()


def main() -> None:
    args = parse_args()
    # Paramiko logs tracebacks from its transport thread (docker-py resets the logger level),
    # so its records are discarded: connection errors are handled and reported by the script itself.
    paramiko_log = logging.getLogger("paramiko")
    paramiko_log.addHandler(logging.NullHandler())
    paramiko_log.propagate = False
    try:
        sys.exit(args.func(args))
    except NodeUnreachableError as e:
        print(f"[NODE UNREACHABLE] {e}")
        sys.exit(EXIT_UNREACHABLE)
    except CommandError as e:
        print(f"[COMMAND ERROR] '{e.cmd}': {e}")
        sys.exit(EXIT_FAILED)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(EXIT_FAILED)
    except DockerException as e:
        print(f"[DOCKER API ERROR] {e}")
        sys.exit(EXIT_UNREACHABLE)


if __name__ == "__main__":
    main()
