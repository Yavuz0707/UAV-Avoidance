#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
TASK13_CHAIN_CONTAINER=uav-task15-4-p02-chain \
TASK13_CHAIN_RESULTS="$root/results/task15-4-p02-chain" \
    exec "$root/scripts/status_task13_22_full_chain.sh"
