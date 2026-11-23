#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

check_ue() {
    local ue="$1"
    local subnet="$2"
    local address=''

    for ((attempt = 1; attempt <= 60; attempt++)); do
        address="$(docker compose exec -T "$ue" ip -4 -o addr show dev uesimtun0 2>/dev/null | awk '{print $4}')" || true
        if [[ "$address" == "$subnet".*/* ]]; then
            break
        fi
        sleep 2
    done

    if [[ "$address" != "$subnet".*/* ]]; then
        echo "$ue did not receive an address in $subnet.0.0/16" >&2
        return 1
    fi

    docker compose exec -T "$ue" ip route replace 10.77.0.0/24 dev uesimtun0
    docker compose exec -T "$ue" ping -I uesimtun0 -c 3 -W 2 10.77.0.10
    echo "$ue: $address, user-plane connectivity OK"
}

check_ue ue1 10.45
check_ue ue2 10.46
