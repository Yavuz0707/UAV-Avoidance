#!/usr/bin/env bash
# Run from the repository root in the existing network-disabled CPU image.
set -eu
export PYTHONPATH="$PWD/src"
unset PYTHONOPTIMIZE
start=$SECONDS

/usr/bin/python3 -B -m unittest discover -s tests -v
for world in empty civilian_demo; do
  printf '\nEnd-to-end physics inspection for %s\n' "$world"
  timeout --kill-after=5s 30s /usr/bin/python3 -B tests/gazebo-transport-integration.py "$world"
done
printf '\nOffline Gazebo regression\n'
/usr/bin/python3 -B tests/gazebo-regression.py

printf '\nTask 5 checks passed in %s seconds (container wall time)\n' "$((SECONDS - start))"
