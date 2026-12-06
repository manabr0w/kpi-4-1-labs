#!/usr/bin/env bash
# Summarise the Lab 4 captures with tshark (from netshoot): the same filters as used in Wireshark.
set -euo pipefail

HERE=$(cd "$(dirname "$0")/.." && pwd)
NETSHOOT=nicolaka/netshoot:v0.13@sha256:a20c2531bf35436ed3766cd6cfe89d352b050ccc4d7005ce6400adf97503da1b
DIR=$(cd "${LAB4_OUT:-$HERE}" && pwd)
OUT=$DIR/results/analysis.txt

ts() {
    docker run --rm -v "$DIR/captures:/cap:ro" "$NETSHOOT" tshark -n -r "/cap/$1" "${@:2}" 2>/dev/null
}

show() {
    local pcap=$1 filter=$2
    shift 2
    printf '\n--- %s | filter: %s\n' "$pcap" "$filter"
    ts "$pcap" -Y "$filter" -T fields -E header=y -E separator=$'\t' "$@" | column -t -s $'\t'
}

TCP=(-e frame.number -e tcp.stream -e ip.src -e tcp.srcport -e ip.dst -e tcp.dstport -e _ws.col.Info)
HTTP=(-e frame.number -e tcp.stream -e ip.src -e tcp.srcport -e ip.dst -e tcp.dstport
    -e http.request.method -e http.request.uri -e http.response.code -e http.response.phrase)

{
    for f in normal database failure recovered; do
        [[ -f $DIR/captures/$f.pcap ]] || continue
        printf '\n===== %s.pcap: %s packets\n' "$f" "$(ts "$f.pcap" | wc -l)"
    done

    show normal.pcap dns -e frame.number -e dns.id -e dns.flags.response -e dns.qry.name -e dns.qry.type -e dns.a
    show normal.pcap "tcp.flags.syn == 1 || (tcp.flags.ack == 1 && tcp.seq == 1 && tcp.ack == 1 && tcp.len == 0)" "${TCP[@]}"
    show normal.pcap http "${HTTP[@]}"
    printf '\n--- normal.pcap | TCP conversations\n'
    ts normal.pcap -q -z conv,tcp | sed -n '/<->/p'

    show database.pcap "tcp.port == 6379" "${TCP[@]}"
    show database.pcap resp -e frame.number -e tcp.stream -e ip.src -e tcp.srcport -e ip.dst -e tcp.dstport -e _ws.col.Info
    printf '\n--- database.pcap | Follow TCP Stream (ascii) of the Redis connection\n'
    stream=$(ts database.pcap -Y resp -T fields -e tcp.stream | awk 'NR == 1')
    ts database.pcap -q -z "follow,tcp,ascii,$stream" | sed -n '/^Node 0/,$p'

    if [[ -f $DIR/captures/failure.pcap ]]; then
        show failure.pcap "http.response.code == 502 || (http.request && tcp)" "${HTTP[@]}"
        show failure.pcap "tcp.flags.syn == 1 || tcp.flags.reset == 1" "${TCP[@]}"
    fi
    if [[ -f $DIR/captures/recovered.pcap ]]; then
        show recovered.pcap "tcp.flags.syn == 1" "${TCP[@]}"
        show recovered.pcap http "${HTTP[@]}"
    fi
} | tee "$OUT"
echo
echo "saved: results/analysis.txt"
