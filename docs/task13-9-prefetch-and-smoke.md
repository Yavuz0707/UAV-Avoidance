# Task 13.9 prepared servers and PPO pipeline smoke

**WIP.** Option A stopped after 24,000 logged decisions with a 0-decision checkpoint. Option B, checkpoint validation, and the learning curves were not run. [Resume notes](task13-9-resume-notes.md)

## Protocol

The stock physics step, controller, observation definition, reward weights and split definitions are inherited from Task 13.8. Both prepared servers and vertical attenuation are opt-in. The default still uses a fresh server and a vertical action scale of 1.0. The alternate vertical scale is 0.25 and is advisor-unconfirmed. It multiplies the normalized vertical request before slew and leaves the action space three-dimensional. No APF or safety layer is active.

The vector derives episode seeds from the base seed and episode index. The worker prepares the layout from an identical draw without advancing the live RNG. At reset it only accepts a prepared server with the chosen spec key. A failed preparation or resumption is counted separately and the worker tries a fresh start of the same spec. Used and unused servers retain separate process-group records so cleanup can reach them even after an injected worker crash.

The first preparation prototype left warmed servers running while paused. The next prototype capped concurrent starts and suspended each verified spare. A long ten-worker run later logged native heap corruption and lost a worker. The failed run is retained. The final design also isolates every native Gazebo client in a distinct Python process, with at most four concurrent starts controlled by crash-releasing file locks. On resumption the controller verifies that the paused timestamp and iteration still match. The active 25-substep and contact-journal checks are still in force. Preparation and simulation use distinct Gazebo partitions. No test layout is generated or executed by the smoke and measurement commands.

The learning check is a bounded pipeline smoke. Gymnasium and VecEnv supply S1 training layouts only. PPO uses separate 64×64 actor and critic networks, a CPU device, seed zero, and default hyperparameters apart from the rollout and minibatch sizes selected for the vector width. VecNormalize saves observation and discounted-reward statistics with each checkpoint. Validation replays the frozen snapshots from the 25,000-decision boundaries on the same 20 validation seeds with deterministic actions and updates disabled. Untrained weights and a straight-line reference use the same seeds. Replaying after checkpoint creation keeps validation out of the training rollout and its throughput measurement. The smoke provides no test-split or thesis outcome estimate. [Stable-Baselines3 PPO](https://stable-baselines3.readthedocs.io/en/master/modules/ppo.html) · [VecNormalize](https://stable-baselines3.readthedocs.io/en/master/guide/vec_envs.html)

## Prepared-server measurements

Fresh and prepared episodes agreed exactly on positions, timestamps, observations and rewards in all 30 layouts, five per family. Each comparison included 32 observations and 31 actions. The isolated-client crash probe replaced one worker and left zero Gazebo orphans. Pure tests covered same-seed fallback on failed preparation, replacement of a dead spare, retained RNG state, and shutdown of an unused spare.

| Workers | Measured seconds | Decisions/s | Mean visible reset (s) | P95 reset (s) | Prepared / already ready | Peak summed RSS (GiB) | Minimum available (GiB) | Faults |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 300.029 | 66.13 | 0.714 | 2.498 | 147 / 101 | 4.75 | 3.90 | 0 |
| 8 | 90.023 | 67.54 | 0.829 | 2.873 | 41 / 27 | 3.84 | 4.36 | 0 |
| 6 | 90.406 | 54.29 | 1.143 | 3.118 | 36 / 19 | 2.92 | 4.83 | 0 |

All final profiles exceeded the 1.5 GiB headroom floor. Eight workers were selected by measured rate and headroom. The shorter eight- and six-worker screens do not establish a precise throughput ranking against the five-minute result. The ten-worker profile was 120% faster than Task 13.8's 30.00 decisions/s fresh-switch run and still 61% below Task 13.7's 169.92 fixed-layout rate. Summed RSS can count shared pages more than once. The prepared cases reuse a completed exact boundary, and the remaining reset delay includes waiting for a spare to finish.

The initial ten-worker prototype stopped after 20.099 s with one preparation fault, whose underlying error was not captured. A later ten-worker prototype stopped at 246.490 s after a native heap-corruption message and a disconnected worker. Free memory stayed above 3 GiB at the sampled times. Cross-thread native-client activity was a suspected cause, not established from a native stack trace. The process-isolated profiles above completed with no observed faults or restarts. [Evidence directory](../results/task13-9-2cCmiRhT/)

## Paired altitude probes

The nominal spawn center is 0.075 m. Warmup put the X3 at 0.454396 m across the 360 trials. The configured proxy radius is 0.37 m, so with ground at zero the lower center bound is 0.37 m. This leaves 0.084396 m of margin at hover. With a 3.00 m ceiling the corresponding upper center bound is 2.63 m. Every sampled goal used z = 0.45 m. The script issued zero vertical command and the observed straight-line center altitude ranged from 0.398506 to 0.456992 m across both options.

| Validation family | Physical tops (m) | Zone tops (m) | Random lower endings A / B (each of 10) | Straight-line A and B (each of 10) |
| --- | --- | --- | --- | --- |
| S1 static | 1.30 | — | 6 / 0 | 4 goals, 6 contacts |
| S2 narrow passage | 1.30 | — | 6 / 0 | 4 goals, 6 contacts |
| S3 encounter | 0.85 | — | 5 / 0 | 3 goals, 7 contacts |
| S4 side crossing | 0.85 | — | 6 / 0 | 4 goals, 6 contacts |
| S5 multiple obstacles | 0.85, 1.30 | 1.30 | 6 / 0 | 4 goals, 3 contacts, 3 zone entries |
| X1 restricted zone | 1.30 | 1.30 | 6 / 0 | 4 goals, 6 zone entries |
| **Total** | | | **35 / 60 (58.3%) vs. 0 / 60 (0%)** | **23 goals, 28 contacts, 9 zone entries per option** |

A used scale 1.0 and B used 0.25. Random A also ended in 24 timeouts and one contact, and random B in 58 timeouts and two contacts. Neither had any upper-boundary endings. All 120 zero-command episodes timed out. There were zero infrastructure faults in 360 episodes, which ran in 531.20 s. Each policy arm used the same 10 validation layout seeds per family.

Using the 0.37 m proxy, center heights above 1.67 m and 1.22 m would geometrically clear 1.30 m and 0.85 m tops, respectively, both within the allowed center heights. These are clearance calculations. A controlled overflight was not verified. No warmup climb was tried because increased start altitude could change which obstacles block a route, and the paired experiment held geometry and start height fixed.

## Regression and artifact checks

The offline Task 5 runner passed 152 Python tests, both read-only integration cases and all 15 Gazebo checks. The CPU benchmark suite ran 94 cases with 90 passing and four training-dependent CartPole cases intentionally skipped. Across the two suites, 242 tests passed, including six new tests. The retained detector probes matched expectations in 52/52 fixture and 15/15 validation trials. The v2 replay reproduced all six traces exactly across five resets, with 0.0 m maximum deviation for both X3 and obstacle poses.

The initial PPO A attempt ran through the first 1,000 decisions, then was stopped once a record-writing error was identified. The writer printed JSON to stdout instead of writing to its open file. The original logs and artifacts are saved as the logging prototype. The corrected run reused the same seed and settings.

## Reproduction

Use Ubuntu WSL and the existing CPU images. Extract the packages used by the verified Task 13.8 workflow and build the same native journal in a temporary directory. All Docker simulation and training commands run offline.

```bash
out=$(mktemp -d "$PWD/results/task13-9-replay-XXXXXXXX")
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

for phase in equivalence orphan; do
  run /usr/bin/python3 -Bu tests/task13-9-verification.py "$phase" --output "/evidence/$phase.json"
done
for n in 10 8 6; do
  sec=90
  [[ "$n" != 10 ]] || sec=300
  run /usr/bin/python3 -Bu tests/task13-9-verification.py throughput --workers "$n" \
      --seconds "$sec" --output "/evidence/throughput-$n.json"
done
run /usr/bin/python3 -Bu tests/task13-9-verification.py altitude --workers 10 \
    --scales 1.0 0.25 --output /evidence/altitude.json
```

The smoke command uses the selected worker count and writes each policy run in its own evidence directory. The replay command verifies the checkpoint and VecNormalize checksums, freezes statistics, and evaluates the designated validation seeds.

```bash
# Set best to the worker count selected by the evidence in this report.
run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py train --workers "$best" --scale 1.0 --output /evidence/ppo-a
run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py evaluate --workers "$best" --scale 1.0 --output /evidence/ppo-a
run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py train --workers "$best" --scale 0.25 --output /evidence/ppo-b
run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py evaluate --workers "$best" --scale 0.25 --output /evidence/ppo-b
run /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py chart --runs /evidence/ppo-a /evidence/ppo-b \
    --output /evidence/learning-curves.png
run bash tests/task5-checks.sh
```
