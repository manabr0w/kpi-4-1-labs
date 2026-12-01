"""Override (or reset) the {$LR1.VISITS.DELTA.MAX} template macro on the lr1-app host."""

from __future__ import annotations

import argparse
import time

from setup import APP_HOST
from zbx import Zabbix, load_env

MACRO = "{$LR1.VISITS.DELTA.MAX}"
TRIGGER = "LR1 app: visits grow faster than {$LR1.VISITS.DELTA.MAX} per check"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("value", nargs="?", help="host-level threshold; omit to remove the override")
    args = parser.parse_args()

    api = Zabbix()
    api.login("Admin", load_env()["ZBX_ADMIN_PASSWORD"])
    host = api.require("host.get", {"filter": {"host": APP_HOST}, "output": ["hostid"]})
    existing = api.one("usermacro.get", {"hostids": host["hostid"], "filter": {"macro": MACRO},
                                         "output": ["hostmacroid"]})
    if args.value is None:
        if existing:
            api.call("usermacro.delete", [existing["hostmacroid"]])
        print(f"{APP_HOST}: override removed, template value applies")
    elif existing:
        api.call("usermacro.update", {"hostmacroid": existing["hostmacroid"], "value": args.value})
        print(f"{APP_HOST}: {MACRO} = {args.value}")
    else:
        api.call("usermacro.create", {"hostid": host["hostid"], "macro": MACRO, "value": args.value})
        print(f"{APP_HOST}: {MACRO} = {args.value}")

    print("waiting for the trigger to be re-evaluated (up to 90 s)...")
    deadline = time.time() + 90
    trigger: dict = {}
    while time.time() < deadline:
        trigger = api.one("trigger.get", {"host": APP_HOST, "filter": {"description": TRIGGER},
                                          "output": ["description", "value"], "expandDescription": True,
                                          "selectItems": ["lastvalue"]}) or {}
        wanted = "1" if args.value is not None and float(args.value) < 2 else "0"
        if trigger.get("value") == wanted:
            break
        time.sleep(5)
    state = "PROBLEM" if trigger.get("value") == "1" else "OK"
    print(f"trigger: {trigger.get('description')} -> {state} (last delta = {trigger['items'][0]['lastvalue']})")


if __name__ == "__main__":
    main()
