# Task 13.9 resume notes

## State at shutdown

Option A (z scale 1.0) was stopped before reaching 150,000 decisions. The final completed rollout logged 24,000 decisions. The latest persisted checkpoint is at **0 decisions**, including the PPO model and its matching VecNormalize state. Earlier complete rollouts and the halted logging prototype are retained under `results/task13-9-2cCmiRhT`. Option B (z scale 0.25) was never started and has no checkpoint. Validation and the learning-curves chart were not run.

The model and normalization files in the last manifest row are `ppo-000000.zip` and `vecnormalize-000000.pkl`. Their SHA-256 hashes are `e5baa3e3caecebb5af2cd6a33c2d11013d0ce4d1c3dc01350f58659773ec03b3` and `ba3fecbe5115ac8cf70f56be99d7fd2a156c7d762d8d534b8e11366acb32cfea`, respectively.

## Continuation limits

The current training CLI always starts a new run and has no checkpoint resume flag. Checkpoints persist the model, optimizer serialization and VecNormalize statistics. The experiment does not persist the active Gazebo sessions, the per-worker episode and seed cursor, or all RNG states. Exact continuation at the same rollout boundary is therefore unsupported. The current evaluator can reload saved checkpoints. To finish a directly comparable 150,000-decision run without a discontinuity, replay A from seed 0 with the original configuration and start B from seed 0. A checkpoint warm start would be a different experiment requiring a code change.

## Exact commands

Run from the checkout in Ubuntu 24.04 WSL. Use the existing images. The replay writes to a new directory and leaves the partial evidence in place.

```bash
cd /home/yavuz/projects/UAV-Avoidance
old="$PWD/results/task13-9-2cCmiRhT"
out=$(mktemp -d "$PWD/results/task13-9-resume-XXXXXXXX")
scratch=$(mktemp -d)
mkdir "$scratch/rl"
bash tests/build-functional-ledger.sh "$scratch/libfunctional-ledger.so"
docker run --rm --network none --pull never uav-avoidance-rl-cpu:task6.2 \
  tar -C /opt/rl-venv/lib/python3.12 -cf - site-packages | tar -C "$scratch/rl" -xf -

run() {
  docker run --rm --init --network none --pull never --user "$(id -u):$(id -g)" \
    -v "$PWD:/workspace:ro" -v "$out:/evidence" \
    -v "$scratch/libfunctional-ledger.so:/plugin.so:ro" -v "$scratch/rl/site-packages:/rl:ro" \
    -e PYTHONPATH=/workspace/src:/rl -e GZ_IP=127.0.0.1 \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -w /workspace uav-avoidance-dev:task1 "$@"
}

# Optional replay of the persisted A checkpoints in a separate evidence copy.
cp -a "$old/ppo-a" "$out/ppo-a-saved"
run timeout --kill-after=15s 1800s /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py evaluate \
  --workers 8 --scale 1.0 --output /evidence/ppo-a-saved

# Restart A and start B with the original seed, rollout sizes and PPO configuration.
run timeout --kill-after=15s 10800s /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py train \
  --workers 8 --scale 1.0 --decisions 150000 --output /evidence/ppo-a
run timeout --kill-after=15s 1800s /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py evaluate \
  --workers 8 --scale 1.0 --output /evidence/ppo-a
run timeout --kill-after=15s 10800s /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py train \
  --workers 8 --scale 0.25 --decisions 150000 --output /evidence/ppo-b
run timeout --kill-after=15s 1800s /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py evaluate \
  --workers 8 --scale 0.25 --output /evidence/ppo-b

run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py chart \
  --runs /evidence/ppo-a /evidence/ppo-b --output /evidence/learning-curves.png
```

The runner fixes training seed 0, CPU, S1 train layouts, an MLP with two 64-unit layers per network, and 125 steps per worker per rollout with minibatches of 125. Each 25,000-decision checkpoint has a paired normalization file. Evaluation uses the fixed validation seeds 200000 through 200019. The test split remains sealed.
