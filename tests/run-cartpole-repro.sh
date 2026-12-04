#!/usr/bin/env bash
# Run from the repository root in Ubuntu WSL. This is an optional full experiment.
set -eu

if [[ $# -ne 1 || ! ${1-} =~ ^[[:alnum:]][[:alnum:]_-]*$ ]]; then
  printf 'Usage: bash tests/run-cartpole-repro.sh NEW_RESULTS_DIRECTORY_NAME\n' >&2
  exit 2
fi

output="$PWD/results/$1"
mkdir -- "$output"
printf 'seed\ttraining_exit\tevaluation_exit\n' > "$output/status.tsv"

run_offline() {
  docker run --rm --pull=never --network none --init \
    --mount "type=bind,source=$PWD/src,target=/workspace/src,readonly" \
    --mount "type=bind,source=$output,target=/workspace/experiments" \
    uav-avoidance-rl-cpu:task6.2 "$@"
}

failed=0
for seed in 42 43 44; do
  run_dir="experiments/seed-$seed"
  training_exit=0
  evaluation_exit=skipped
  printf 'Training seed %s\n' "$seed"
  run_offline timeout --kill-after=5s 180s python -B -m rl_benchmarks.train_ppo \
    --output-dir "$run_dir" --timesteps 50000 --seed "$seed" \
    > "$output/seed-$seed.train.log" 2>&1 || training_exit=$?

  if [[ $training_exit -eq 0 ]]; then
    evaluation_exit=0
    printf 'Evaluating seed %s in a fresh container\n' "$seed"
    run_offline timeout --kill-after=5s 60s python -B -m rl_benchmarks.evaluate_ppo \
      --run-dir "$run_dir" --first-seed 10000 --episodes 20 \
      > "$output/seed-$seed.eval.log" 2>&1 || evaluation_exit=$?
  fi

  printf '%s\t%s\t%s\n' "$seed" "$training_exit" "$evaluation_exit" >> "$output/status.tsv"
  printf 'Seed %s: training=%s evaluation=%s\n' "$seed" "$training_exit" "$evaluation_exit"
  if [[ $training_exit -ne 0 || $evaluation_exit != 0 ]]; then
    failed=1
  fi
done

exit "$failed"
