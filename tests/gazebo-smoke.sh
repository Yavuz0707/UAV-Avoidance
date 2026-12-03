#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
log=$(mktemp)
trap 'rm -f -- "$log"' EXIT

status=0
env -u DISPLAY -u WAYLAND_DISPLAY timeout --kill-after=5s 30s \
    gz sim -s -r --iterations 100 -v 4 scenarios/empty.sdf 2>&1 \
    | sed -E 's/\x1b\[[0-9;]*m//g' > "$log" || status=$?
cat "$log"

if (( status != 0 )); then
    printf 'Gazebo exited with status %s\n' "$status" >&2
    exit "$status"
fi

if grep -Eiq '\[(err|error|warn|wrn)\]|(^|[[:space:]])(error|fatal):|segmentation fault|terminate called' "$log"; then
    printf 'Gazebo reported a warning or error\n' >&2
    exit 1
fi

grep -Fq 'Loaded system [gz::sim::systems::Physics]' "$log"
grep -Fq '/world/task1_empty' "$log"
grep -Fq 'Shutting down gz-sim-server' "$log"
printf 'PASS: Gazebo loaded the empty world and physics system, then exited without warnings or errors (100 requested iterations).\n'
