"""Export the custom Zabbix template and the Lab 3 hosts to YAML files in exports/."""

from __future__ import annotations

from pathlib import Path

from setup import APP_HOST, CUSTOM_TEMPLATE, DOCKER_HOST, SNMP_HOST
from zbx import Zabbix, load_env

EXPORTS = Path(__file__).resolve().parent.parent / "exports"


def main() -> None:
    api = Zabbix()
    api.login("Admin", load_env()["ZBX_ADMIN_PASSWORD"])
    EXPORTS.mkdir(exist_ok=True)
    template = api.require("template.get", {"filter": {"host": CUSTOM_TEMPLATE}, "output": ["templateid"]})
    hosts = api.call("host.get", {"filter": {"host": [DOCKER_HOST, SNMP_HOST, APP_HOST]}, "output": ["hostid"]})
    targets = {
        "template_lr1_app_by_http.yaml": {"templates": [template["templateid"]]},
        "hosts_lab3.yaml": {"hosts": [h["hostid"] for h in hosts]},
    }
    for name, options in targets.items():
        data = api.call("configuration.export", {"format": "yaml", "options": options})
        (EXPORTS / name).write_text(data)
        print(f"exported: exports/{name}")


if __name__ == "__main__":
    main()
