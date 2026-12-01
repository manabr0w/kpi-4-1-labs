# Lab 3 - Network infrastructure monitoring

Zabbix 7.0 LTS + agent 2 + SNMP device + web scenario + Grafana, monitoring the Lab 1 project
(`../lab1`) without changing it.

## Topology

```
host
 ├─ lab1 (unchanged)     proxy :8080 -> app -> db
 └─ lab3-monitoring 172.30.0.0/24
     ├─ zabbix-db        postgres, not published
     ├─ zabbix-server    polls agent / SNMP / web scenario
     ├─ zabbix-web       127.0.0.1:8081
     ├─ net-device       net-snmp, SNMPv2c read-only for 172.30.0.0/24 only
     ├─ grafana          127.0.0.1:3000, Zabbix plugin, read-only API user
     └─ mailpit          SMTP for notifications, UI 127.0.0.1:8025
 zabbix-agent (agent2)   host network + host PID, listens on 172.30.0.1:10050 only,
                         Docker socket mounted read-only
```

The server reaches the Lab 1 proxy through the host port: `http://host.docker.internal:8080/`.

## Quick start

```bash
make all
```

`make all` creates `.env` with random secrets, starts Lab 1, starts the stack, waits for Zabbix
and applies the configuration through the API (`provision/setup.py`, safe to run again).

| URL | Login |
|---|---|
| http://localhost:8081 | `Admin` / `ZBX_ADMIN_PASSWORD` from `.env` |
| http://localhost:3000 | `admin` / `GF_ADMIN_PASSWORD` from `.env` |
| http://localhost:8025 | Mailpit, no login |

## What is configured

| Host | Templates / items | Trigger |
|---|---|---|
| `lab3-docker-host` | Linux by Zabbix agent, Docker by Zabbix agent 2, `lr1.db.running` (dependent on `docker.container_info[lab1-db-1]`) | LR1 db container is stopped or missing |
| `lr1-app` | web scenario `LR1 app` (1 step), custom template `LR1 App by HTTP` | LR1 app is unavailable through the web proxy |
| `net-device-01` | Network Generic Device by SNMP, `zabbix[host,snmp,available]` | SNMP device is unreachable |

Custom template `LR1 App by HTTP`: HTTP agent master item -> dependent item (JSONPath `$.visits`)
-> calculated item (growth per check), trigger with the `{$LR1.VISITS.DELTA.MAX}` macro.

Extension: action `LR1 incident notification` notifies on problem and recovery by e-mail (Mailpit)
and, when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set in `.env`, through the stock Zabbix
Telegram webhook media type.

## Useful targets

```bash
make zabbix-get
make snmp-walk
make snmp-wrong-community
make experiment
make macro-low
make macro-reset
make export
make mail
make clean
```

## Files

| Path | Purpose |
|---|---|
| `docker-compose.yml` | monitoring stack |
| `snmpd/` | image of the emulated network device |
| `grafana/provisioning/` | plugin, Zabbix datasource, dashboard provider |
| `grafana/dashboards/lr1-monitoring.json` | dashboard (6 panels) |
| `provision/zbx.py` | minimal Zabbix API client |
| `provision/setup.py` | hosts, items, web scenario, triggers, template, users, action |
| `provision/experiment.py` | controlled outage with measured delays -> `results/outage.json` |
| `provision/macro.py` | host-level macro override demo |
| `provision/export.py` | exports to `exports/` |
| `exports/` | Zabbix template/hosts YAML, Grafana dashboard JSON |

`.env` holds all secrets and is not committed. The SNMP community is stored in Zabbix as a secret
macro, so exports do not contain it.
