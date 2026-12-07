# Lab 2: inventory and verification of the Lab 1 container network (Python + SSH + Docker CLI/API).
#   make       - install dependencies, deploy Lab 1 into the VM and run the full inventory
#   make help  - list all targets
# Variables can be overridden: make inventory SSH_HOST=lab2-vm PROXY_URL=http://192.168.122.10:8080/

SHELL      := /bin/bash
PY         := .venv/bin/python
APP        := $(PY) main.py
SSH_HOST   ?= lab2-vm
PROJECT    ?= lab1
PROXY_URL  ?= $(or $(LAB2_PROXY_URL),http://127.0.0.1:18080/)
OUT        ?= results
INTERVAL   ?= 10
COUNT      ?=
ARGS        = --ssh-host $(SSH_HOST) --project $(PROJECT) --proxy-url $(PROXY_URL)
DB         := $(PROJECT)-db-1
SERVICE    ?= app
SSH_BLOCK  := iptables -I INPUT -p tcp --dport 22 -j REJECT --reject-with tcp-reset
SSH_UNBLOCK := iptables -D INPUT -p tcp --dport 22 -j REJECT --reject-with tcp-reset

.DEFAULT_GOAL := all
.PHONY: all help install lint versions vm-create vm-start vm-stop deploy ssh-check \
        exec-demo inventory diff-demo restart-check monitor monitor-demo fault-demo ssh-down docker-down docker-up \
        show-results clean-results clean

all: install deploy inventory ## Install dependencies, deploy Lab 1 into the VM, run the full inventory

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

$(PY):
	python3 -m venv .venv

install: $(PY) ## Create .venv and install pinned dependencies from requirements.txt
	$(PY) -m pip install -q -r requirements.txt
	@$(PY) -m pip freeze | grep -iE '^(docker|paramiko|requests)=='

lint: $(PY) ## Code checks: ruff (style), ruff format (formatting), mypy (types)
	@$(PY) -m pip install -q -r requirements-dev.txt
	$(PY) -m ruff check main.py netinv
	$(PY) -m ruff format --check main.py netinv
	$(PY) -m mypy main.py netinv

versions: $(PY) ## Show Python, library, Docker Engine and Compose versions
	@$(PY) --version
	@$(PY) -m pip freeze | grep -iE '^(docker|paramiko|requests)=='
	@ssh $(SSH_HOST) 'docker version --format "Docker Engine {{.Server.Version}}"; docker compose version'

vm-create: ## Create the QEMU/KVM VM from scratch (vm/create-vm.sh)
	vm/create-vm.sh

vm-start: ## Start the VM in the background (vm/start-vm.sh)
	vm/start-vm.sh
	@for i in $$(seq 1 40); do ssh -o ConnectTimeout=3 -o BatchMode=yes $(SSH_HOST) true 2>/dev/null && exit 0; sleep 3; done; \
		echo "SSH to $(SSH_HOST) is not available yet" >&2; exit 1

vm-stop: ## Shut the VM down (vm/stop-vm.sh)
	vm/stop-vm.sh

deploy: ## Deploy / start Lab 1 inside the VM (vm/deploy-lab1.sh)
	vm/deploy-lab1.sh

ssh-check: ## Check SSH access, Docker Engine and Lab 1 services in the VM
	ssh $(SSH_HOST) 'hostname; id -nG; docker info --format "Docker {{.ServerVersion}}, {{.OperatingSystem}}"; docker compose -p $(PROJECT) ps --format "{{.Name}} {{.State}}"'

exec-demo: $(PY) ## SSH error handling: success, command error, unreachable node
	@$(APP) $(ARGS) exec "docker compose -p $(PROJECT) ps --format '{{.Name}} {{.State}}'"; echo "exit code: $$?"; echo
	@$(APP) $(ARGS) exec "docker inspect no-such-container"; echo "exit code: $$?"; echo
	@$(APP) $(ARGS) --ssh-port 2299 exec "hostname"; echo "exit code: $$?"

inventory: $(PY) ## Full cycle: CLI + API, checks, HTTP, comparison -> inventory.json, report.csv
	$(APP) $(ARGS) --out $(OUT) inventory

diff-demo: $(PY) ## Stop the DB between CLI and API polls to show difference detection (results/diff-demo)
	@mkdir -p $(OUT)
	@$(APP) $(ARGS) --out $(OUT)/diff-demo inventory --pause-between 15 > $(OUT)/diff-demo.log 2>&1 & \
		sleep 7; ssh $(SSH_HOST) 'docker stop $(DB)' >/dev/null; \
		wait; ssh $(SSH_HOST) 'docker start $(DB)' >/dev/null; \
		sed -n '/=== 7/,/=== 8/p' $(OUT)/diff-demo.log; rm -f $(OUT)/diff-demo.log

restart-check: $(PY) ## Restart a service (SERVICE=app) and verify that State.StartedAt is updated
	$(APP) $(ARGS) --out $(OUT) restart-check --service $(SERVICE)

monitor: $(PY) ## Periodic monitoring -> monitoring.csv (INTERVAL=10, COUNT= for endless, Ctrl+C to stop)
	$(APP) $(ARGS) --out $(OUT) monitor --interval $(INTERVAL) $(if $(COUNT),--count $(COUNT))

monitor-demo: $(PY) ## Automated monitoring: normal -> DB stopped -> recovered (fresh monitoring.csv)
	@mkdir -p $(OUT)
	@rm -f $(OUT)/monitoring.csv
	@$(APP) $(ARGS) --out $(OUT) monitor --interval 5 --count 14 & \
		sleep 17; ssh $(SSH_HOST) 'docker stop $(DB)' >/dev/null; \
		sleep 25; ssh $(SSH_HOST) 'docker start $(DB)' >/dev/null; wait

fault-demo: $(PY) ## Monitoring survives SSH and Docker Engine failures -> results/faults/monitoring.csv
	@mkdir -p $(OUT)/faults
	@rm -f $(OUT)/faults/monitoring.csv
	@$(APP) $(ARGS) --out $(OUT)/faults monitor --interval 5 --count 18 & \
		sleep 12; $(MAKE) -s ssh-down; \
		sleep 30; $(MAKE) -s docker-down; \
		sleep 20; $(MAKE) -s docker-up; wait

ssh-down: ## Node failure: reject SSH (port 22) in the VM for 20 s, then unblock automatically
	@ssh $(SSH_HOST) "sudo systemd-run --quiet --collect sh -c 'sleep 1; $(SSH_BLOCK); sleep 20; $(SSH_UNBLOCK)'"
	@echo ">>> SSH to $(SSH_HOST) is blocked for 20 s"

docker-down: ## Docker Engine failure: stop the docker service and its socket in the VM
	@ssh $(SSH_HOST) 'sudo systemctl stop docker.socket docker.service'
	@echo ">>> Docker Engine on $(SSH_HOST) is stopped"

docker-up: ## Start Docker Engine in the VM and the Lab 1 containers again
	@ssh $(SSH_HOST) 'sudo systemctl start docker.socket docker.service && docker compose -p $(PROJECT) start >/dev/null 2>&1'
	@echo ">>> Docker Engine and project $(PROJECT) on $(SSH_HOST) are started"

show-results: ## Print a short summary of the result files
	@echo "--- $(OUT)/report.csv"; cat $(OUT)/report.csv 2>/dev/null || echo "(missing)"
	@echo "--- $(OUT)/monitoring.csv"; cat $(OUT)/monitoring.csv 2>/dev/null || echo "(missing)"
	@echo "--- $(OUT)/inventory.json"; $(PY) -c "import json; d=json.load(open('$(OUT)/inventory.json')); \
		print('host:', d['host'], ' project:', d['project'], ' collected_at:', d['collected_at']); \
		print('port policy:', d['port_policy']['status']); \
		print('http chain: proxy->app', d['http']['proxy_to_app'], ' app->db', d['http']['app_to_db']); \
		print('comparison: matched', len(d['comparison']['matched']), ' diffs', len(d['comparison']['diffs']))" 2>/dev/null || echo "(missing)"

clean-results: ## Delete generated result files
	rm -rf $(OUT)/inventory.json $(OUT)/report.csv $(OUT)/monitoring.csv $(OUT)/restart-check.json $(OUT)/diff-demo $(OUT)/faults $(OUT)/video

clean: ## Remove .venv and Python caches (results are kept)
	rm -rf .venv __pycache__ netinv/__pycache__
