#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

for tool in docker jq; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Missing required command: $tool" >&2
        exit 1
    fi
done

if ! docker compose version >/dev/null 2>&1; then
    echo 'Docker Compose plugin is not available' >&2
    exit 1
fi

if ! docker info --format '{{.OSType}}' 2>/dev/null | grep -qx linux; then
    echo 'Start Docker with Linux containers before running this script' >&2
    exit 1
fi

docker compose config --quiet

echo 'Building local Open5GS and UERANSIM images, then starting the two-slice lab...'
docker compose build nrf gnb
docker compose up -d

echo 'Checking both UE data paths...'
if ! bash docker/check-slices.sh; then
    echo 'Initial check failed; reconnecting the gNB and UEs once...'
    if ! bash docker/reconnect-slices.sh; then
        echo 'The lab is running, but connectivity verification failed.' >&2
        echo 'Inspect: docker compose ps -a' >&2
        echo 'Inspect: docker compose logs --tail=80 gnb ue1 ue2 amf smf1 smf2 upf1 upf2' >&2
        exit 1
    fi
fi

echo 'Both slices are connected. Run: bash docker/measure-slices.sh'
