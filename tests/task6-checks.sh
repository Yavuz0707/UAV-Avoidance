#!/usr/bin/env bash
# Run from the repository root inside the existing offline CPU benchmark image.
set -eu
export PYTHONPATH="$PWD/src"
unset PYTHONOPTIMIZE
start=$SECONDS

# The PPO unit tests include a 16-step training and checkpoint reload check.
timeout --kill-after=5s 60s python -B -m unittest discover -s tests/benchmarks -v
timeout --kill-after=5s 45s python -B -m rl_benchmarks.cartpole_smoke

printf '\nTask 6 checks passed in %s seconds (container wall time)\n' "$((SECONDS - start))"
