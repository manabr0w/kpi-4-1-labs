.DEFAULT_GOAL := help
SHELL := /bin/bash
COMPOSE := docker compose
LAB1_DIR := ../lab1
SNMP := docker run --rm --network lab3-monitoring --entrypoint "" lab3-snmpd:1.0
ENV_KEYS = $$(grep -v '^\#' .env | xargs)

.PHONY: help init lab1 up wait provision all ps logs zabbix-get snmp-walk snmp-wrong-community curl-app experiment fail-db restore-db \
        macro-low macro-reset export mail down clean lint

help:
	@echo "Lab 3 - monitoring with Zabbix, SNMP and Grafana"
	@echo "  make all          init + start LR1 + up + wait + provision (one command)"
	@echo "  make init         create .env with random secrets (once)"
	@echo "  make lab1         start the Lab 1 project (web proxy on :8080)"
	@echo "  make up / down    start / stop the monitoring stack"
	@echo "  make provision    configure Zabbix through the API (idempotent)"
	@echo "  make zabbix-get   query the agent from the server container"
	@echo "  make snmp-walk    sysName, sysUpTime, ifDescr, ifTable from net-device"
	@echo "  make snmp-wrong-community   show that a wrong community gets no answer"
	@echo "  make experiment   stop LR1 db, record problem/recovery times"
	@echo "  make fail-db / restore-db   manual outage"
	@echo "  make macro-low / macro-reset   host-level macro override demo"
	@echo "  make export       export Zabbix template and hosts to exports/"
	@echo "  make mail         list notifications received by Mailpit"
	@echo "  make clean        remove the stack together with its volumes"

.env:
	@umask 077; { \
	  echo "POSTGRES_PASSWORD=$$(openssl rand -hex 16)"; \
	  echo "ZBX_ADMIN_PASSWORD=$$(openssl rand -hex 12)"; \
	  echo "ZBX_GRAFANA_USER=grafana"; \
	  echo "ZBX_GRAFANA_PASSWORD=$$(openssl rand -hex 12)"; \
	  echo "GF_ADMIN_PASSWORD=$$(openssl rand -hex 12)"; \
	  echo "SNMP_COMMUNITY=lab3ro$$(openssl rand -hex 4)"; \
	  echo "DOCKER_GID=$$(getent group docker | cut -d: -f3)"; \
	} > .env
	@echo ".env created (mode 600)"

init: .env

lab1:
	@$(MAKE) -s -C $(LAB1_DIR) up >/dev/null
	@curl -s -o /dev/null -w "LR1 proxy http://localhost:8080/ -> %{http_code}\n" http://localhost:8080/

up: .env
	$(COMPOSE) up -d --build

wait:
	@echo "waiting for Zabbix web and server..."
	@until [ "$$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8081/)" = 200 ] && \
	  $(COMPOSE) logs zabbix-server 2>&1 | grep -q 'server #0 started'; do sleep 3; done
	@# A fresh schema has no planner statistics; without ANALYZE the first host.create can hang for minutes.
	@$(COMPOSE) exec -T zabbix-db psql -U zabbix -d zabbix -qc 'ANALYZE'
	@echo "Zabbix is ready: http://localhost:8081/"

provision:
	python3 provision/setup.py

all: init lab1 up wait provision ps

ps:
	$(COMPOSE) ps --format 'table {{.Service}}\t{{.Image}}\t{{.State}}\t{{.Ports}}'

logs:
	$(COMPOSE) logs zabbix-server | tail -20

zabbix-get:
	@for k in agent.ping agent.version 'system.cpu.load[all,avg1]' 'docker.containers.discovery'; do \
	  echo "== $$k"; $(COMPOSE) exec -T zabbix-server zabbix_get -s zabbix-agent -k "$$k" | cut -c1-300; done

snmp-walk:
	@. ./.env; \
	  $(SNMP) snmpget -v2c -c "$$SNMP_COMMUNITY" net-device 1.3.6.1.2.1.1.5.0 1.3.6.1.2.1.1.3.0; \
	  $(SNMP) snmpwalk -v2c -c "$$SNMP_COMMUNITY" net-device 1.3.6.1.2.1.2.2.1.2; \
	  $(SNMP) snmpwalk -v2c -c "$$SNMP_COMMUNITY" net-device 1.3.6.1.2.1.2.2 | head -24

snmp-wrong-community:
	@$(SNMP) snmpget -v2c -c wrong-community -t 1 -r 1 net-device 1.3.6.1.2.1.1.5.0 || echo "no answer: community rejected"

curl-app:
	curl -s -w "\nHTTP %{http_code}, %{time_total}s\n" http://localhost:8080/

experiment:
	python3 provision/experiment.py

fail-db:
	docker compose -p lab1 stop db

restore-db:
	docker compose -p lab1 start db

macro-low:
	python3 provision/macro.py 1

macro-reset:
	python3 provision/macro.py

export:
	python3 provision/export.py
	@. ./.env; curl -s -u "admin:$$GF_ADMIN_PASSWORD" http://localhost:3000/api/dashboards/uid/lab3-lr1 | \
	  python3 -c "import json,sys; d=json.load(sys.stdin)['dashboard']; d.pop('id',None); d.pop('version',None); print(json.dumps(d, indent=2))" \
	  > exports/grafana_lr1_monitoring.json && echo "exported: exports/grafana_lr1_monitoring.json"

mail:
	@curl -s http://localhost:8025/api/v1/messages | python3 -c "import json,sys; \
	[print(m['Created'][:19].replace('T',' '), 'UTC |', m['Subject']) for m in json.load(sys.stdin)['messages']]"

down:
	$(COMPOSE) down

clean:
	@$(COMPOSE) down -v --remove-orphans || true

lint:
	ruff check provision && mypy provision
