#!/usr/bin/env bash
# Lab 4 workflow: packet captures of the running Lab 1 project and the Nginx wrong-port experiment.
set -euo pipefail

HERE=$(cd "$(dirname "$0")/.." && pwd)
LAB1=${LAB1:-$(cd "$HERE/../lab1" && pwd)}
NETSHOOT=nicolaka/netshoot:v0.13@sha256:a20c2531bf35436ed3766cd6cfe89d352b050ccc4d7005ce6400adf97503da1b
PROXY=lab1-proxy-1
APP=lab1-app-1
DB=lab1-db-1
URL=${URL:-http://127.0.0.1:8080/}
APP_PORT=${APP_PORT:-8000}
BAD_PORT=${BAD_PORT:-8080}
CONF=$LAB1/nginx/nginx.conf
ORIG=$HERE/nginx/default.conf.orig
OUT=${LAB4_OUT:-$HERE}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
CAP=$OUT/captures
RES=$OUT/results
CAPTURER=lab4-tcpdump

mkdir -p "$CAP" "$RES" "$HERE/nginx"

say() { printf '\n== %s\n' "$*"; }

in_ns() {
    local target=$1
    shift
    docker run --rm --network "container:$target" "$NETSHOOT" "$@"
}

start_capture() {
    local target=$1 file=$2
    docker rm -f "$CAPTURER" >/dev/null 2>&1 || true
    # pcap goes to stdout, so the file belongs to the current user, not root.
    docker run --rm -i --name "$CAPTURER" --network "container:$target" "$NETSHOOT" \
        tcpdump -i any -U -w - >"$CAP/$file" 2>"$RES/${file%.pcap}-tcpdump.txt" &
    CAPTURE_PID=$!
    for _ in $(seq 50); do
        grep -q 'listening on' "$RES/${file%.pcap}-tcpdump.txt" 2>/dev/null && break
        sleep 0.2
    done
    say "capturing in the network namespace of $target -> captures/$file"
    echo "docker run --rm -i --network container:$target nicolaka/netshoot:v0.13 tcpdump -i any -U -w - > captures/$file"
    head -2 "$RES/${file%.pcap}-tcpdump.txt"
}

stop_capture() {
    sleep 1
    docker kill --signal INT "$CAPTURER" >/dev/null
    wait "$CAPTURE_PID" || true
    tail -3 "$RES/${1%.pcap}-tcpdump.txt"
    ls -l "$CAP/$1"
}

request() {
    say "curl -i $URL"
    curl -sS -i --max-time 5 "$URL" | tee "$RES/$1-response.txt"
    echo
}

write_conf() {
    # The file is bind-mounted into the proxy; rewriting it in place keeps the inode the container sees.
    cat "$1" >"$CONF"
}

reload_nginx() {
    say "nginx -t && nginx -s reload (in $PROXY)"
    docker exec "$PROXY" nginx -t
    docker exec "$PROXY" nginx -s reload
    sleep 1
}

backup() {
    if grep -q "server app:$APP_PORT;" "$CONF"; then
        cp "$CONF" "$ORIG"
        say "saved working config -> nginx/default.conf.orig"
    elif [[ -f $ORIG ]]; then
        say "config is already changed; keeping the saved working copy nginx/default.conf.orig"
    else
        echo "unexpected config: no 'server app:$APP_PORT;' in $CONF and no backup" >&2
        exit 1
    fi
}

cmd_check() {
    say "Lab 1 services"
    docker compose -p lab1 ps --format 'table {{.Service}}\t{{.Name}}\t{{.Image}}\t{{.State}}\t{{.Ports}}'
    say "container addresses in lab1-net"
    for c in $PROXY $APP $DB; do
        printf '%-14s %s\n' "$c" "$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$c")"
    done
    say "listening TCP ports: app and db"
    in_ns "$APP" ss -tln
    in_ns "$DB" ss -tln
    say "upstream in the Nginx config"
    grep -n 'server app' "$CONF"
    request check
}

cmd_normal() {
    start_capture "$PROXY" normal.pcap
    say "dig @127.0.0.11 app (in the proxy namespace)"
    echo "docker run --rm --network container:$PROXY nicolaka/netshoot:v0.13 dig @127.0.0.11 app"
    in_ns "$PROXY" dig @127.0.0.11 app | tee "$RES/normal-dig.txt"
    request normal
    stop_capture normal.pcap
}

cmd_database() {
    start_capture "$DB" database.pcap
    request database
    stop_capture database.pcap
}

cmd_break() {
    backup
    sed "s/server app:$APP_PORT;/server app:$BAD_PORT;/" "$ORIG" >"$HERE/nginx/default.conf.broken"
    write_conf "$HERE/nginx/default.conf.broken"
    diff -u --label "before: nginx.conf" --label "after: nginx.conf" "$ORIG" "$CONF" >"$RES/nginx-change.diff" || true
    say "config change (results/nginx-change.diff)"
    cat "$RES/nginx-change.diff"
    reload_nginx
}

cmd_restore() {
    [[ -f $ORIG ]] || { echo "no backup at $ORIG" >&2; exit 1; }
    write_conf "$ORIG"
    cmp "$ORIG" "$CONF"
    say "working config restored (identical to nginx/default.conf.orig)"
    grep -n 'server app' "$CONF"
    reload_nginx
}

cmd_failure() {
    cmd_break
    local since
    since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    start_capture "$PROXY" failure.pcap
    request failure
    stop_capture failure.pcap
    docker logs --since "$since" "$PROXY" >"$RES/nginx-failure.log" 2>&1
    say "Nginx log for this request (results/nginx-failure.log)"
    cat "$RES/nginx-failure.log"
}

cmd_recovered() {
    cmd_restore
    start_capture "$PROXY" recovered.pcap
    request recovered
    stop_capture recovered.pcap
}

case ${1:-} in
    check | normal | database | break | restore | failure | recovered) "cmd_$1" ;;
    *)
        echo "usage: $0 {check|normal|database|break|restore|failure|recovered}" >&2
        exit 2
        ;;
esac
