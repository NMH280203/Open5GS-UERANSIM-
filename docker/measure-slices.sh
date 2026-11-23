#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

duration="${IPERF_DURATION:-15}"
results_dir="${RESULTS_DIR:-results/run-$(date -u +%Y%m%d-%H%M%S)}"
if ! [[ "$duration" =~ ^[0-9]+$ ]] || (( duration < 5 )); then
    echo 'IPERF_DURATION must be an integer of at least 5 seconds' >&2
    exit 1
fi
load_ping_count=$((duration - 2))
if (( load_ping_count > 10 )); then
    load_ping_count=10
fi
mkdir -p "$results_dir"

measure_ue() {
    local ue="$1"
    local label="$2"
    local server_ip=10.77.0.10
    local ue_ip
    local node

    ue_ip="$(docker compose exec -T "$ue" ip -4 -o addr show dev uesimtun0 | awk '{sub(/\/.*/, "", $4); print $4}')"
    test -n "$ue_ip"
    node="$(docker compose exec -T "$ue" nr-cli --dump | head -1)"
    docker compose exec -T "$ue" nr-cli "$node" -e ps-list > "$results_dir/${label}-session.txt"

    docker compose exec -T "$ue" ip route replace 10.77.0.0/24 dev uesimtun0 src "$ue_ip"

    echo "$label: đo RTT không tải"
    docker compose exec -T "$ue" ping -I uesimtun0 -c 20 -W 2 "$server_ip" \
        > "$results_dir/${label}-ping.txt"
    echo "$label: đo uplink"
    docker compose exec -T "$ue" iperf3 -c "$server_ip" -B "$ue_ip" \
        -t "$duration" -J > "$results_dir/${label}-uplink.json"
    echo "$label: đo downlink và RTT có tải"
    docker compose exec -T "$ue" iperf3 -c "$server_ip" -B "$ue_ip" \
        -t "$duration" -R -J > "$results_dir/${label}-downlink.json" &
    local iperf_pid=$!
    sleep 1
    docker compose exec -T "$ue" ping -I uesimtun0 -c "$load_ping_count" -W 2 "$server_ip" \
        > "$results_dir/${label}-loaded-ping.txt"
    wait "$iperf_pid"
}

measure_ue ue1 slice-000001
measure_ue ue2 slice-000002

printf 'slice,uplink_mbps,downlink_mbps,idle_ping_avg_ms,loaded_ping_avg_ms,idle_loss_percent,loaded_loss_percent\n' > "$results_dir/summary.csv"
for label in slice-000001 slice-000002; do
    uplink="$(jq -er '.end.sum_received.bits_per_second / 1000000' "$results_dir/${label}-uplink.json")"
    downlink="$(jq -er '.end.sum_received.bits_per_second / 1000000' "$results_dir/${label}-downlink.json")"
    ping_avg="$(awk -F '[ =/]+' '/^rtt min\/avg\/max/ {print $7}' "$results_dir/${label}-ping.txt")"
    loaded_ping_avg="$(awk -F '[ =/]+' '/^rtt min\/avg\/max/ {print $7}' "$results_dir/${label}-loaded-ping.txt")"
    ping_loss="$(awk -F '[, %]+' '/packets transmitted/ {print $6}' "$results_dir/${label}-ping.txt")"
    loaded_ping_loss="$(awk -F '[, %]+' '/packets transmitted/ {print $6}' "$results_dir/${label}-loaded-ping.txt")"
    test -n "$ping_avg"
    test -n "$loaded_ping_avg"
    test -n "$ping_loss"
    test -n "$loaded_ping_loss"
    printf '%s,%s,%s,%s,%s,%s,%s\n' "${label#slice-}" "$uplink" "$downlink" \
        "$ping_avg" "$loaded_ping_avg" "$ping_loss" "$loaded_ping_loss" \
        >> "$results_dir/summary.csv"
done

echo "Results written to $results_dir/"
cat "$results_dir/summary.csv"
