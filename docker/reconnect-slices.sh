#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

docker compose restart gnb
sleep 2
docker compose restart ue1 ue2
bash docker/check-slices.sh
