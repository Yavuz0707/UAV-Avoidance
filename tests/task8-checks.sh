#!/usr/bin/env bash
# Run from the repository root in the existing offline Gazebo CPU image.
set -euo pipefail
export PYTHONPATH="$PWD/src"
unset PYTHONOPTIMIZE

if [[ $# -eq 0 ]]; then
  for suite in test_physics_validation test_measurement_metrics test_contact_validation test_passive_physics_report; do
    timeout --kill-after=5s 30s /usr/bin/python3 -SB -m unittest discover -s tests -p "$suite.py" -v
  done
  sdf_result=$(timeout --kill-after=5s 20s gz sdf -k scenarios/contact_validation.sdf 2>&1)
  printf 'Contact fixture SDF: %s\n' "$sdf_result"
  [[ $sdf_result == 'Valid.' ]]
elif [[ $# -eq 5 && $1 == --saved-artifacts ]]; then
  timeout --kill-after=5s 30s /usr/bin/python3 -SB -m uav_avoidance.analysis.passive_physics_report \
    --physics "$2" --measurements "$3" --contact "$4" | cmp -- "$5" -
  printf 'PASS saved Task 8 consolidation matched byte for byte\n'
else
  printf 'Usage: bash tests/task8-checks.sh [--saved-artifacts PHYSICS METRICS CONTACT CONSOLIDATED_JSON]\n' >&2
  exit 2
fi
