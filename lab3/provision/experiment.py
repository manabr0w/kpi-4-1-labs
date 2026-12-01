"""Controlled outage: stop the Lab 1 database, wait for problems, restore it, wait for recovery."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from zbx import Zabbix, load_env

WATCHED_TAGS = ("lr1-app", "lr1-db")
RESULTS = Path(__file__).resolve().parent.parent / "results" / "outage.json"


def stamp(ts: float) -> str:
    return datetime.fromtimestamp(int(ts)).strftime("%H:%M:%S")


def compose(project: str, action: str, service: str) -> float:
    subprocess.run(["docker", "compose", "-p", project, action, service], check=True, capture_output=True)
    return time.time()


def watched_problems(api: Zabbix, since: float) -> list[dict]:
    events = api.call("event.get", {
        "source": 0, "object": 0, "value": 1, "time_from": int(since) - 1, "output": ["eventid", "name", "clock",
                                                                                      "r_eventid", "severity"],
        "selectTags": ["tag", "value"], "sortfield": ["clock"],
    })
    return [e for e in events if any(t["tag"] == "component" and t["value"] in WATCHED_TAGS for t in e["tags"])]


def recovery_clock(api: Zabbix, event: dict) -> int | None:
    if event["r_eventid"] == "0":
        return None
    recovery = api.call("event.get", {"eventids": event["r_eventid"], "output": ["clock"]})
    return int(recovery[0]["clock"]) if recovery else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="lab1")
    parser.add_argument("--service", default="db")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--hold", type=int, default=60, help="keep the service stopped after problems appear, s")
    args = parser.parse_args()

    api = Zabbix()
    api.login("Admin", load_env()["ZBX_ADMIN_PASSWORD"])

    stopped_at = compose(args.project, "stop", args.service)
    print(f"[{stamp(stopped_at)}] service {args.project}/{args.service} stopped, waiting for problems...")
    deadline = time.time() + args.timeout
    problems: list[dict] = []
    while time.time() < deadline:
        problems = watched_problems(api, stopped_at)
        if {t["value"] for p in problems for t in p["tags"] if t["tag"] == "component"} >= set(WATCHED_TAGS):
            break
        time.sleep(2)
    for p in problems:
        print(f"[{stamp(int(p['clock']))}] PROBLEM: {p['name']}")

    print(f"holding the outage for {args.hold} s so it is visible on graphs...")
    time.sleep(args.hold)
    started_at = compose(args.project, "start", args.service)
    print(f"[{stamp(started_at)}] service started, waiting for recovery...")
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        problems = watched_problems(api, stopped_at)
        if problems and all(p["r_eventid"] != "0" for p in problems):
            break
        time.sleep(2)

    rows = []
    for p in problems:
        opened, closed = int(p["clock"]), recovery_clock(api, p)
        rows.append({"problem": p["name"], "stopped_at": stamp(stopped_at), "problem_at": stamp(opened),
                     "detection_delay_s": round(opened - stopped_at), "started_at": stamp(started_at),
                     "resolved_at": stamp(closed) if closed else None,
                     "recovery_delay_s": round(closed - started_at) if closed else None})
    print(f"\n{'problem':58} {'stopped':8} {'problem':8} {'delay':>5}  {'started':8} {'resolved':8} {'delay':>5}")
    for r in rows:
        print(f"{r['problem'][:58]:58} {r['stopped_at']:8} {r['problem_at']:8} {r['detection_delay_s']:>4}s  "
              f"{r['started_at']:8} {r['resolved_at'] or '-':8} {str(r['recovery_delay_s']) + 's':>5}")
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps({"date": datetime.fromtimestamp(stopped_at).strftime("%Y-%m-%d"), "events": rows},
                                  indent=2, ensure_ascii=False) + "\n")
    print(f"\nsaved: {RESULTS}")


if __name__ == "__main__":
    main()
