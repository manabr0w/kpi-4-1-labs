# Lab 4 — Network traffic analysis (DNS, TCP, HTTP, Redis) and a broken Nginx upstream

Captures traffic of the running Lab 1 project (`proxy` → `app` → `db`) and analyses it in Wireshark.
Lab 1 itself is not changed; only the advanced part temporarily edits its Nginx config and restores it byte for byte.

## Topology (Lab 1, network `lab1-net` 172.28.0.0/24)

| Service | Container | Address | Port |
|---|---|---|---|
| proxy (nginx 1.30.7) | lab1-proxy-1 | 172.28.0.4 | 80, published as host 8080 |
| app (Flask + gunicorn, 2 workers) | lab1-app-1 | 172.28.0.3 | 8000 |
| db (Redis 7.4.12) | lab1-db-1 | 172.28.0.2 | 6379 |

`GET /` runs `INCR visits` in Redis (redis-py sends it as `INCRBY visits 1`) and returns the new value as JSON.

## How the capture works

tcpdump runs in a throwaway `nicolaka/netshoot` container started with `--network container:<target>`.
It shares the network namespace of the target container, exactly like `nsenter -t <pid> -n`, but needs no sudo.
The pcap is streamed to stdout, so the files belong to the current user.
`dig @127.0.0.11 app` is run the same way inside the proxy namespace (Docker embedded DNS).

## Quick start

```bash
make all
```

`all` = `lab1` → `check` → `normal` → `database` → `failure` → `recovered` → `analyze`.
Open the captures with `make wireshark` (needs the `wireshark` package).

| Target | What it does |
|---|---|
| `check` | Lab 1 services, container IPs, listening ports of app/db, upstream line, one request |
| `normal` | capture in the proxy namespace while running `dig app` and `curl -i` → `captures/normal.pcap` |
| `database` | capture in the Redis namespace while repeating the request → `captures/database.pcap` |
| `failure` | back up the config, change `server app:8000;` to `app:8080`, `nginx -t`, `nginx -s reload`, capture the 502 → `captures/failure.pcap`, `results/nginx-failure.log`, `results/nginx-change.diff` |
| `recovered` | restore the original config, `nginx -t`, reload, capture a successful request → `captures/recovered.pcap` |
| `restore` | restore the working config only |
| `analyze` | tshark summary of all captures (packet numbers, `tcp.stream`, HTTP, RESP, Follow TCP Stream) → `results/analysis.txt` |

Variables: `URL` (default `http://127.0.0.1:8080/`), `APP_PORT` (8000), `BAD_PORT` (8080), `LAB1` (path to Lab 1).

`LAB4_OUT=video make …` writes captures and results to `video/` instead (ignored by git), so a demo run does not overwrite the files the report is based on. The working config backup always stays in `nginx/`.

Stop other clients of the proxy (for example the Lab 3 monitoring stack) before capturing, otherwise their requests appear in the files.

## Files

| Path | Content |
|---|---|
| `scripts/lab4.sh` | capture workflow and the wrong-port experiment |
| `scripts/analyze.sh` | tshark summary with the Wireshark filters from the assignment |
| `captures/*.pcap` | `normal`, `database`, `failure`, `recovered` |
| `nginx/default.conf.orig` | working Nginx config saved before the change |
| `nginx/default.conf.broken` | the config with the wrong upstream port |
| `results/nginx-change.diff` | the change "before → after" |
| `results/nginx-failure.log` | Nginx log lines for the failed request |
| `results/*-response.txt`, `normal-dig.txt` | HTTP responses and the DNS answer seen during the captures |
| `results/analysis.txt` | output of `make analyze` |

## Wireshark filters used

| Filter | Shows |
|---|---|
| `dns` | DNS query and response |
| `tcp.flags.syn == 1` | SYN and SYN/ACK |
| `tcp.stream eq N` | one TCP connection |
| `http.request`, `http.response` | HTTP requests and responses |
| `tcp.port == 6379`, `resp` | Redis exchange (RESP) |
| `tcp.flags.reset == 1` | RST packets |
| `http.response.code == 502` | 502 responses |
