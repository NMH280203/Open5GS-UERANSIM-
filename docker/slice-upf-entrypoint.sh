#!/usr/bin/env bash

source /usr/local/bin/helper_functions.sh
setup_container_interfaces "$@"
set -euo pipefail

# Each slice has its own UPF, so a qdisc on its TUN and data-facing link
# applies the configured cap only to that slice's user-plane traffic.
data_dev="$(ip -o -4 addr show | awk '$4 ~ /^10\.77\.0\./ { print $2; exit }')"
if [[ -z "$data_dev" ]]; then
    echo 'Data network interface not found' >&2
    exit 1
fi

tc qdisc replace dev ogstun root tbf rate "$SLICE_DOWNLINK_RATE" burst 128kb latency 50ms
tc qdisc replace dev "$data_dev" root tbf rate "$SLICE_UPLINK_RATE" burst 128kb latency 50ms

exec open5gs-upfd "$@"
