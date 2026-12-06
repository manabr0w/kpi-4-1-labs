SHELL := /bin/bash
RUN := scripts/lab4.sh
OUT := $(or $(LAB4_OUT),.)

.PHONY: help all lab1 check normal database failure recovered restore analyze wireshark logs clean

help: ## Show available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'

all: lab1 check normal database failure recovered analyze ## Run the whole lab: basic and advanced parts

lab1: ## Start Lab 1 (proxy -> app -> db) if it is not running
	$(MAKE) -C ../lab1 up

check: ## Lab 1 services, addresses, listening ports, upstream line, one request
	@$(RUN) check

normal: ## Capture in the proxy namespace: dig app + HTTP request -> captures/normal.pcap
	@$(RUN) normal

database: ## Capture in the Redis namespace: HTTP request -> captures/database.pcap
	@$(RUN) database

failure: ## Point Nginx to a closed app port, capture the 502 -> captures/failure.pcap + Nginx log
	@$(RUN) failure

recovered: ## Restore the working config, capture a request -> captures/recovered.pcap
	@$(RUN) recovered

restore: ## Restore the working Nginx config only
	@$(RUN) restore

analyze: ## Packet numbers, streams, HTTP and Redis exchange from all captures -> results/analysis.txt
	@scripts/analyze.sh

wireshark: ## Open all captures in Wireshark
	@for f in $(OUT)/captures/*.pcap; do wireshark -r "$$f" >/dev/null 2>&1 & done

logs: ## Last lines of the Nginx log
	docker compose -p lab1 logs --tail 20 proxy

clean: restore ## Restore the config and delete captures and results
	rm -f $(OUT)/captures/*.pcap $(OUT)/results/*
