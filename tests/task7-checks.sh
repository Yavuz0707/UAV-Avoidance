#!/usr/bin/env bash
# Run from the repository root inside the existing offline CPU benchmark image.
set -euo pipefail
export PYTHONPATH="$PWD/src"
unset PYTHONOPTIMIZE
start=$SECONDS

if [[ $# -eq 0 ]]; then
  for suite in experiment_eval import_reports potential_diagnostics research_report; do
    pattern="test_${suite}.py"
    if [[ ! -f "tests/benchmarks/$pattern" ]]; then
      printf 'Missing fixture suite: %s\n' "$pattern" >&2
      exit 1
    fi
    printf '\nTask 7 fixture suite: %s\n' "$suite"
    timeout --kill-after=5s 30s python -B -m unittest discover -s tests/benchmarks -p "$pattern" -v
  done
elif [[ $# -eq 1 && $1 == --saved-artifacts ]]; then
  printf '\nTask 7 optional saved-artifact replay\n'
  timeout --kill-after=5s 60s python -SB - <<'PY'
import json
from pathlib import Path
import subprocess
import sys


def run_module(name, *args, input_data=None):
    return subprocess.run(
        [sys.executable, "-B", "-m", name, *args], input=input_data,
        stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout


results = Path("results")
cartpole = results / "task7-3-cartpole-comparison.json"
diagnostics = results / "task7-4-potential-diagnostics.json"
consolidated = results / "task7-5-research-summary.json"

imported = run_module(
    "rl_benchmarks.import_reports",
    "--original", str(results / "task6-5-cartpole-ppo"),
    "--batch", str(results / "task6-6-cartpole-ppo"),
)
if imported != cartpole.read_bytes():
    raise SystemExit("FAIL saved CartPole comparison differs from the replay")
runs = json.loads(imported)["runs"]
checkpoints = sum(row["run"]["reproducibility"]["checkpoint_verified"] is True for row in runs)
print(f"PASS saved CartPole comparison matched exactly ({len(runs)} runs, {checkpoints} verified checkpoints)")

regenerated = run_module("potential_diagnostics")
report = run_module(
    "benchmark_experiments.research_report",
    "--cartpole", str(cartpole),
    "--diagnostics", str(diagnostics),
    "--ppo-reproducibility", str(results / "task6-6-cartpole-ppo/aggregate.json"),
    "--diagnostics-replay-stdin", input_data=regenerated,
)
data = json.loads(report)
if data["scalar_diagnostics"]["numerical_replay_matches"] is not True:
    raise SystemExit("FAIL regenerated numerical diagnostics differ from the saved fields")
print(f"PASS numerical replay matched ({len(data['scalar_diagnostics']['fields'])} fields, excluding wall times)")
if report != consolidated.read_bytes():
    raise SystemExit("FAIL consolidated research summary differs from the replay")
print("PASS consolidated research summary matched byte for byte")
PY
else
  printf 'Usage: bash tests/task7-checks.sh [--saved-artifacts]\n' >&2
  exit 2
fi

printf '\nTask 7 checks passed in %s seconds (container wall time)\n' "$((SECONDS - start))"
