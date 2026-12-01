"""Idempotent Zabbix configuration for Lab 3 through the Zabbix API."""

from __future__ import annotations

from typing import Any

from zbx import Zabbix, load_env

DEFAULT_ADMIN_PASSWORD = "zabbix"

DOCKER_HOST = "lab3-docker-host"
SNMP_HOST = "net-device-01"
APP_HOST = "lr1-app"
APP_URL = "http://host.docker.internal:8080/"
WEB_SCENARIO = "LR1 app"
WEB_STEP = "Front page"
CUSTOM_TEMPLATE = "LR1 App by HTTP"
MEDIA_TYPE = "Mailpit (lab)"
TELEGRAM_MEDIA_TYPE = "Telegram"
ACTION = "LR1 incident notification"

ITEM_AGENT, ITEM_INTERNAL, ITEM_CALCULATED, ITEM_DEPENDENT, ITEM_HTTP = 0, 5, 15, 18, 19
VALUE_FLOAT, VALUE_TEXT, VALUE_UINT = 0, 4, 3
PP_BOOL_TO_DECIMAL, PP_JSONPATH = 6, 12
SEVERITY_WARNING, SEVERITY_AVERAGE, SEVERITY_HIGH = 2, 3, 4


def ids(objects: list[dict[str, Any]], key: str) -> list[dict[str, str]]:
    return [{key: o[key]} for o in objects]


class Setup:
    def __init__(self, api: Zabbix, env: dict[str, str]) -> None:
        self.api = api
        self.env = env

    def run(self) -> None:
        self.admin_password()
        self.api.call("host.update", {"hostid": self.host_id("Zabbix server"), "status": 1})
        names = ("Lab3/Docker hosts", "Lab3/Network devices", "Lab3/Applications")
        groups = {name: self.host_group(name) for name in names}
        docker_host = self.docker_host(groups["Lab3/Docker hosts"])
        snmp_host = self.snmp_host(groups["Lab3/Network devices"])
        template = self.custom_template()
        app_host = self.app_host(groups["Lab3/Applications"], template)
        self.db_running_item(docker_host)
        self.web_scenario(app_host)
        self.snmp_availability_item(snmp_host)
        self.triggers()
        self.grafana_user(list(groups.values()))
        self.notifications()
        self.discover_now([docker_host, snmp_host])
        print("Zabbix configuration applied.")

    def admin_password(self) -> None:
        new = self.env["ZBX_ADMIN_PASSWORD"]
        used = self.api.login("Admin", new, DEFAULT_ADMIN_PASSWORD)
        if used == DEFAULT_ADMIN_PASSWORD:
            self.api.call("user.update", {"userid": "1", "current_passwd": used, "passwd": new})
            self.api.login("Admin", new)
            print("Default Admin password changed.")

    def host_id(self, name: str) -> str:
        host = self.api.one("host.get", {"filter": {"host": name}, "output": ["hostid"]})
        if host is None:
            raise SystemExit(f"host {name} not found")
        return host["hostid"]

    def template_ids(self, *names: str) -> list[dict[str, str]]:
        found = self.api.call("template.get", {"filter": {"host": list(names)}, "output": ["templateid"]})
        return ids(found, "templateid")

    def host_group(self, name: str) -> str:
        group = self.api.one("hostgroup.get", {"filter": {"name": name}, "output": ["groupid"]})
        return group["groupid"] if group else self.api.call("hostgroup.create", {"name": name})["groupids"][0]

    def upsert_host(self, name: str, params: dict[str, Any]) -> str:
        host = self.api.one("host.get", {"filter": {"host": name}, "output": ["hostid"]})
        if host:
            params = {k: v for k, v in params.items() if k != "interfaces"}
            self.api.call("host.update", {"hostid": host["hostid"], **params})
            return host["hostid"]
        return self.api.call("host.create", {"host": name, **params})["hostids"][0]

    def docker_host(self, group: str) -> str:
        return self.upsert_host(DOCKER_HOST, {
            "groups": [{"groupid": group}],
            "interfaces": [{"type": 1, "main": 1, "useip": 0, "ip": "", "dns": "zabbix-agent", "port": "10050"}],
            "templates": self.template_ids("Linux by Zabbix agent", "Docker by Zabbix agent 2"),
        })

    def snmp_host(self, group: str) -> str:
        return self.upsert_host(SNMP_HOST, {
            "groups": [{"groupid": group}],
            "interfaces": [{"type": 2, "main": 1, "useip": 0, "ip": "", "dns": "net-device", "port": "161",
                            "details": {"version": 2, "bulk": 1, "community": "{$SNMP_COMMUNITY}"}}],
            "templates": self.template_ids("Network Generic Device by SNMP"),
            "macros": [{"macro": "{$SNMP_COMMUNITY}", "value": self.env["SNMP_COMMUNITY"], "type": 1}],
        })

    def app_host(self, group: str, template: str) -> str:
        return self.upsert_host(APP_HOST, {"groups": [{"groupid": group}], "templates": [{"templateid": template}]})

    def upsert_item(self, hostid: str, key: str, params: dict[str, Any]) -> str:
        item = self.api.one("item.get", {"hostids": hostid, "filter": {"key_": key}, "output": ["itemid"],
                                         "templated": None})
        if item:
            self.api.call("item.update", {"itemid": item["itemid"], **{k: v for k, v in params.items()
                                                                     if k not in ("type", "value_type")}})
            return item["itemid"]
        return self.api.call("item.create", {"hostid": hostid, "key_": key, **params})["itemids"][0]

    def db_running_item(self, hostid: str) -> None:
        interface = self.api.require("hostinterface.get", {"hostids": hostid, "output": ["interfaceid"]})
        master = self.upsert_item(hostid, "docker.container_info[lab1-db-1]", {
            "name": "LR1 db container: info", "type": ITEM_AGENT, "value_type": VALUE_TEXT, "delay": "30s",
            "interfaceid": interface["interfaceid"], "history": "1d",
            "tags": [{"tag": "component", "value": "lr1-db"}],
        })
        self.upsert_item(hostid, "lr1.db.running", {
            "name": "LR1 db container: running", "type": ITEM_DEPENDENT, "value_type": VALUE_UINT,
            "master_itemid": master, "tags": [{"tag": "component", "value": "lr1-db"}],
            "preprocessing": [
                {"type": PP_JSONPATH, "params": "$.State.Running", "error_handler": 0, "error_handler_params": ""},
                {"type": PP_BOOL_TO_DECIMAL, "params": "", "error_handler": 0, "error_handler_params": ""},
            ],
        })

    def web_scenario(self, hostid: str) -> None:
        params = {
            "name": WEB_SCENARIO, "delay": "30s", "retries": 1,
            "steps": [{"name": WEB_STEP, "url": APP_URL, "status_codes": "200", "timeout": "10s", "no": 1}],
            "tags": [{"tag": "component", "value": "lr1-app"}],
        }
        existing = self.api.one("httptest.get", {"hostids": hostid, "filter": {"name": WEB_SCENARIO},
                                                 "output": ["httptestid"]})
        if existing:
            self.api.call("httptest.update", {"httptestid": existing["httptestid"], **params})
        else:
            self.api.call("httptest.create", {"hostid": hostid, **params})

    def snmp_availability_item(self, hostid: str) -> None:
        key = "zabbix[host,snmp,available]"
        if not self.api.call("item.get", {"hostids": hostid, "filter": {"key_": key}, "output": ["itemid"]}):
            self.upsert_item(hostid, key, {"name": "SNMP agent availability", "type": ITEM_INTERNAL,
                                           "value_type": VALUE_UINT, "delay": "1m"})

    def upsert_trigger(self, description: str, params: dict[str, Any]) -> None:
        trigger = self.api.one("trigger.get", {"filter": {"description": description}, "output": ["triggerid"],
                                               "templated": False})
        if trigger:
            self.api.call("trigger.update", {"triggerid": trigger["triggerid"], **params})
        else:
            self.api.call("trigger.create", {"description": description, **params})

    def triggers(self) -> None:
        self.upsert_trigger("LR1 app is unavailable through the web proxy (HTTP code is not 200)", {
            "expression": f"last(/{APP_HOST}/web.test.rspcode[{WEB_SCENARIO},{WEB_STEP}])<>200",
            "priority": SEVERITY_HIGH,
            "comments": "Any code other than 200 (including 0 on timeout) means users cannot get the page.",
            "tags": [{"tag": "component", "value": "lr1-app"}],
        })
        self.upsert_trigger("LR1 db container is stopped or missing", {
            "expression": (f"last(/{DOCKER_HOST}/lr1.db.running)=0"
                           f" or nodata(/{DOCKER_HOST}/lr1.db.running,2m)=1"),
            "priority": SEVERITY_HIGH,
            "comments": "Running=0 means the container is stopped; no data for 2m (4 polls) means it is gone.",
            "tags": [{"tag": "component", "value": "lr1-db"}],
        })
        self.upsert_trigger("SNMP device net-device-01 is unreachable", {
            "expression": f"max(/{SNMP_HOST}/zabbix[host,snmp,available],3m)=0",
            "priority": SEVERITY_AVERAGE,
            "comments": "No successful SNMP poll for 3 minutes; a single lost UDP request is not an incident.",
            "tags": [{"tag": "component", "value": "network"}],
        })

    def custom_template(self) -> str:
        group = self.api.one("templategroup.get", {"filter": {"name": "Templates/Lab3"}, "output": ["groupid"]})
        group_id = group["groupid"] if group else self.api.call("templategroup.create",
                                                                {"name": "Templates/Lab3"})["groupids"][0]
        params = {
            "groups": [{"groupid": group_id}],
            "description": "Lab 3 custom template: Lab 1 application over HTTP with a macro-based threshold.",
            "macros": [
                {"macro": "{$LR1.URL}", "value": APP_URL, "description": "Lab 1 web proxy URL"},
                {"macro": "{$LR1.VISITS.DELTA.MAX}", "value": "100",
                 "description": "Max visits counter growth between two checks"},
            ],
        }
        template = self.api.one("template.get", {"filter": {"host": CUSTOM_TEMPLATE}, "output": ["templateid"]})
        if template:
            self.api.call("template.update", {"templateid": template["templateid"], **params})
            tid = template["templateid"]
        else:
            tid = self.api.call("template.create", {"host": CUSTOM_TEMPLATE, **params})["templateids"][0]
        raw = self.upsert_item(tid, "lr1.app.raw", {
            "name": "LR1 app: raw response", "type": ITEM_HTTP, "value_type": VALUE_TEXT, "delay": "30s",
            "url": "{$LR1.URL}", "status_codes": "200", "timeout": "5s", "history": "1d",
            "tags": [{"tag": "component", "value": "lr1-app"}],
        })
        self.upsert_item(tid, "lr1.app.visits", {
            "name": "LR1 app: visits counter", "type": ITEM_DEPENDENT, "value_type": VALUE_UINT,
            "master_itemid": raw, "tags": [{"tag": "component", "value": "lr1-app"}],
            "preprocessing": [{"type": PP_JSONPATH, "params": "$.visits", "error_handler": 0,
                               "error_handler_params": ""}],
        })
        self.upsert_item(tid, "lr1.app.visits.delta", {
            "name": "LR1 app: visits growth between checks", "type": ITEM_CALCULATED, "value_type": VALUE_FLOAT,
            "delay": "30s", "params": "last(//lr1.app.visits)-last(//lr1.app.visits,#2)",
            "tags": [{"tag": "component", "value": "lr1-app"}],
        })
        description = "LR1 app: visits grow faster than {$LR1.VISITS.DELTA.MAX} per check"
        expression = f"last(/{CUSTOM_TEMPLATE}/lr1.app.visits.delta)>{{$LR1.VISITS.DELTA.MAX}}"
        trigger = self.api.one("trigger.get", {"templateids": tid, "filter": {"description": description},
                                               "output": ["triggerid"]})
        params_t = {"expression": expression, "priority": SEVERITY_WARNING,
                    "comments": "Threshold comes from the {$LR1.VISITS.DELTA.MAX} macro (template or host level)."}
        if trigger:
            self.api.call("trigger.update", {"triggerid": trigger["triggerid"], **params_t})
        else:
            self.api.call("trigger.create", {"description": description, **params_t})
        return tid

    def grafana_user(self, group_ids: list[str]) -> None:
        group_params = {"name": "Grafana read-only", "gui_access": 3,
                        "hostgroup_rights": [{"id": g, "permission": 2} for g in group_ids]}
        group = self.api.one("usergroup.get", {"filter": {"name": "Grafana read-only"}, "output": ["usrgrpid"]})
        if group:
            self.api.call("usergroup.update", {"usrgrpid": group["usrgrpid"], **group_params})
            group_id = group["usrgrpid"]
        else:
            group_id = self.api.call("usergroup.create", group_params)["usrgrpids"][0]
        role = self.api.require("role.get", {"filter": {"name": "User role"}, "output": ["roleid"]})
        username = self.env["ZBX_GRAFANA_USER"]
        params = {"roleid": role["roleid"], "usrgrps": [{"usrgrpid": group_id}],
                  "passwd": self.env["ZBX_GRAFANA_PASSWORD"]}
        user = self.api.one("user.get", {"filter": {"username": username}, "output": ["userid"]})
        if user:
            self.api.call("user.update", {"userid": user["userid"], **params})
        else:
            self.api.call("user.create", {"username": username, **params})

    def notifications(self) -> None:
        templates = [
            {"eventsource": 0, "recovery": 0, "subject": "PROBLEM: {EVENT.NAME}",
             "message": "Problem started at {EVENT.TIME} on {EVENT.DATE}\nHost: {HOST.NAME}\n"
                        "Severity: {EVENT.SEVERITY}\nOperational data: {EVENT.OPDATA}\nEvent ID: {EVENT.ID}"},
            {"eventsource": 0, "recovery": 1, "subject": "RESOLVED in {EVENT.DURATION}: {EVENT.NAME}",
             "message": "Problem resolved at {EVENT.RECOVERY.TIME} on {EVENT.RECOVERY.DATE}\n"
                        "Host: {HOST.NAME}\nDuration: {EVENT.DURATION}\nEvent ID: {EVENT.ID}"},
        ]
        params = {"type": 0, "status": 0, "smtp_server": "mailpit", "smtp_port": 1025, "smtp_helo": "lab3.local",
                  "smtp_email": "zabbix@lab3.local", "content_type": 0, "message_templates": templates}
        media = self.api.one("mediatype.get", {"filter": {"name": MEDIA_TYPE}, "output": ["mediatypeid"]})
        if media:
            self.api.call("mediatype.update", {"mediatypeid": media["mediatypeid"], **params})
            media_id = media["mediatypeid"]
        else:
            media_id = self.api.call("mediatype.create", {"name": MEDIA_TYPE, **params})["mediatypeids"][0]
        medias = [{"mediatypeid": media_id, "sendto": ["admin@lab3.local"], "active": 0, "severity": 63,
                   "period": "1-7,00:00-24:00"}]
        operations = [{"operationtype": 0, "opmessage": {"default_msg": 1, "mediatypeid": media_id},
                       "opmessage_usr": [{"userid": "1"}]}]
        telegram_id = self.telegram(templates)
        if telegram_id:
            medias.append({"mediatypeid": telegram_id, "sendto": self.env["TELEGRAM_CHAT_ID"], "active": 0,
                           "severity": 63, "period": "1-7,00:00-24:00"})
            operations.append({"operationtype": 0, "opmessage": {"default_msg": 1, "mediatypeid": telegram_id},
                               "opmessage_usr": [{"userid": "1"}]})
        self.api.call("user.update", {"userid": "1", "medias": medias})
        action = {
            "name": ACTION, "eventsource": 0, "status": 0, "esc_period": "1m",
            "filter": {"evaltype": 0, "conditions": [{"conditiontype": 4, "operator": 5, "value": "3"}]},
            "operations": operations,
            "recovery_operations": [{"operationtype": 11, "opmessage": {"default_msg": 1}}],
        }
        existing = self.api.one("action.get", {"filter": {"name": ACTION}, "output": ["actionid"]})
        if existing:
            action.pop("eventsource")
            self.api.call("action.update", {"actionid": existing["actionid"], **action})
        else:
            self.api.call("action.create", action)

    def telegram(self, templates: list[dict[str, Any]]) -> str | None:
        """Enable the stock Telegram webhook media type; skipped when the bot is not configured in .env."""
        token, chat = self.env.get("TELEGRAM_BOT_TOKEN"), self.env.get("TELEGRAM_CHAT_ID")
        media = self.api.require("mediatype.get", {"filter": {"name": TELEGRAM_MEDIA_TYPE},
                                                   "output": ["mediatypeid", "parameters"]})
        if not (token and chat):
            self.api.call("mediatype.update", {"mediatypeid": media["mediatypeid"], "status": 1})
            print("Telegram is not configured in .env, skipped.")
            return None
        overrides = {"api_token": token, "api_parse_mode": ""}
        parameters = [{"name": p["name"], "value": overrides.get(p["name"], p["value"])} for p in media["parameters"]]
        self.api.call("mediatype.update", {"mediatypeid": media["mediatypeid"], "status": 0,
                                           "parameters": parameters, "message_templates": templates})
        return str(media["mediatypeid"])

    def discover_now(self, hostids: list[str]) -> None:
        rules = self.api.call("discoveryrule.get", {"hostids": hostids, "output": ["itemid"]})
        if rules:
            self.api.call("task.create", [{"type": 6, "request": {"itemid": r["itemid"]}} for r in rules])


def main() -> None:
    api = Zabbix()
    api.wait_ready()
    Setup(api, load_env()).run()


if __name__ == "__main__":
    main()
