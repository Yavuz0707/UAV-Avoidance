# Task 13.9 prepared servers and PPO pipeline smoke

Both detached options completed 150,000 decisions, all scheduled validation checkpoints and the straight-line reference. The original launcher exited during PNG rendering. The study is a pipeline smoke on one scenario family and one training seed per option. [Saved reports](../results/task13-9-detached/) · [Resume notes](task13-9-resume-notes.md)

## Protocol

The stock physics step, controller, observation definition, reward weights and split definitions are inherited from Task 13.8. Both prepared servers and vertical attenuation are opt-in. The default still uses a fresh server and a vertical action scale of 1.0. The alternate vertical scale is 0.25 and is advisor-unconfirmed. It multiplies the normalized vertical request before slew and leaves the action space three-dimensional. No APF or safety layer is active.

The vector derives episode seeds from the base seed and episode index. The worker prepares the layout from an identical draw without advancing the live RNG. At reset it only accepts a prepared server with the chosen spec key. A failed preparation or resumption is counted separately and the worker tries a fresh start of the same spec. Used and unused servers retain separate process-group records so cleanup can reach them even after an injected worker crash.

The first preparation prototype left warmed servers running while paused. The next prototype capped concurrent starts and suspended each verified spare. A long ten-worker run later logged native heap corruption and lost a worker. The failed run is retained. The final design also isolates every native Gazebo client in a distinct Python process, with at most four concurrent starts controlled by crash-releasing file locks. On resumption the controller verifies that the paused timestamp and iteration still match. The active 25-substep and contact-journal checks are still in force. Preparation and simulation use distinct Gazebo partitions. No test layout is generated or executed by the smoke and measurement commands.

The learning check is a bounded pipeline smoke. Gymnasium and VecEnv supply S1 training layouts only. PPO uses separate 64×64 actor and critic networks, a CPU device, seed zero, and default hyperparameters apart from the rollout and minibatch sizes selected for the vector width. VecNormalize saves observation and discounted-reward statistics with each checkpoint. Validation replays the frozen snapshots from the 25,000-decision boundaries on the same 20 validation seeds with deterministic actions and updates disabled. Untrained weights and a straight-line reference use the same seeds. Inline validation runs between training rollouts with two separate workers. Rollout rates exclude those pauses. End-to-end rates include them. The smoke provides no test-split or thesis outcome estimate. [Stable-Baselines3 PPO](https://stable-baselines3.readthedocs.io/en/master/modules/ppo.html) · [VecNormalize](https://stable-baselines3.readthedocs.io/en/master/guide/vec_envs.html)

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

## PPO smoke measurements

Each training row summarizes the preceding 25,000 decisions. Training outcomes are ordered as goal/contact/zone/boundary/timeout/fault. Returns and lengths are episode-weighted. Entropy and approximate KL are from the last rollout update in each interval.

### Option A (z = 1.0)

The train phase completed 150,000 decisions, including inline checkpoint validation, in 3041.31 s (49.32 decisions/s end to end), with 0 faults and 0 restarts.

| Decisions | Mean training return | Outcomes | Lower boundary | Mean length | Entropy | Approx. KL |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 25,000 | -8.778 | 0/1/0/78/55/0 | 41/134 | 179.4 | 4.003 | 0.01098 |
| 50,000 | -7.264 | 0/0/0/8/76/0 | 0/84 | 292.5 | 3.594 | 0.00852 |
| 75,000 | -3.677 | 0/0/0/0/85/0 | 0/85 | 300.0 | 3.039 | 0.01229 |
| 100,000 | -1.458 | 0/0/0/0/80/0 | 0/80 | 300.0 | 2.613 | 0.01368 |
| 125,000 | -0.977 | 0/0/0/0/88/0 | 0/88 | 300.0 | 2.366 | 0.01048 |
| 150,000 | -0.525 | 0/0/0/0/80/0 | 0/80 | 300.0 | 2.099 | 0.00996 |

| Validation checkpoint | Strict success | Contacts | Boundary (lower) | Timeouts | Faults | Mean return | Mean path (m) | Mean abs. action |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Untrained | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -2.850 | 0.202 | 0.008 |
| 25,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -0.524 | 11.450 | 0.468 |
| 50,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -1.243 | 17.637 | 0.820 |
| 75,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -1.115 | 19.701 | 0.926 |
| 100,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -0.251 | 19.717 | 0.933 |
| 125,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -0.324 | 19.692 | 0.949 |
| 150,000 | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -0.023 | 19.727 | 0.948 |
| Straight line | 8/20 | 12/20 | 0/20 (0) | 0/20 | 0/20 | 1.343 | 3.958 | 0.348 |

Across 551 completed training episodes, outcomes were 0/1/0/86/464/0 and 41 hit the lower boundary. Action saturation was 69.23%. Mean absolute applied action change was 0.1837.

Mean absolute reward components per decision were `action_change` 0.01934, `boundary` 0.00229, `collision` 0.00003, `goal` 0.00000, `progress` 0.03091, `safety_margin` 0.00036, `time` 0.01000, `zone` 0.00000.

Rollout throughput ranged from 28.46 to 153.81 decisions/s with mean 102.98. Timed validation windows totaled 1543.28 s. Raw logs preserve each rollout's value loss, clip fraction and explained variance.

### Option B (z = 0.25)

The train phase completed 150,000 decisions, including inline checkpoint validation, in 2740.25 s (54.74 decisions/s end to end), with 0 faults and 0 restarts.

| Decisions | Mean training return | Outcomes | Lower boundary | Mean length | Entropy | Approx. KL |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 25,000 | -9.869 | 0/30/0/21/53/0 | 7/104 | 232.3 | 4.064 | 0.00927 |
| 50,000 | -7.809 | 0/8/0/30/52/0 | 0/90 | 274.4 | 3.847 | 0.01016 |
| 75,000 | -2.002 | 29/1/0/17/43/0 | 16/90 | 271.7 | 3.510 | 0.00711 |
| 100,000 | 1.966 | 74/4/0/10/28/0 | 10/116 | 225.0 | 3.270 | 0.01176 |
| 125,000 | 4.938 | 108/3/0/5/19/0 | 5/135 | 185.0 | 2.991 | 0.00983 |
| 150,000 | 6.024 | 128/4/0/5/12/0 | 5/149 | 166.9 | 2.836 | 0.00718 |

| Validation checkpoint | Strict success | Contacts | Boundary (lower) | Timeouts | Faults | Mean return | Mean path (m) | Mean abs. action |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Untrained | 0/20 | 0/20 | 0/20 (0) | 20/20 | 0/20 | -2.850 | 0.195 | 0.008 |
| 25,000 | 0/20 | 5/20 | 15/20 (0) | 0/20 | 0/20 | -5.500 | 8.088 | 0.613 |
| 50,000 | 0/20 | 0/20 | 20/20 (16) | 0/20 | 0/20 | -3.185 | 11.139 | 0.714 |
| 75,000 | 0/20 | 0/20 | 20/20 (20) | 0/20 | 0/20 | -1.668 | 9.243 | 0.787 |
| 100,000 | 7/20 | 0/20 | 0/20 (0) | 13/20 | 0/20 | 3.276 | 11.079 | 0.746 |
| 125,000 | 16/20 | 0/20 | 2/20 (2) | 2/20 | 0/20 | 7.081 | 8.737 | 0.826 |
| 150,000 | 15/20 | 0/20 | 5/20 (5) | 0/20 | 0/20 | 6.802 | 8.367 | 0.879 |
| Straight line | 8/20 | 12/20 | 0/20 (0) | 0/20 | 0/20 | 1.343 | 3.958 | 0.348 |

Across 684 completed training episodes, outcomes were 339/50/0/88/207/0 and 43 hit the lower boundary. Action saturation was 54.46%. Mean absolute applied action change was 0.2013.

Mean absolute reward components per decision were `action_change` 0.02170, `boundary` 0.00235, `collision` 0.00167, `goal` 0.01130, `progress` 0.02908, `safety_margin` 0.00100, `time` 0.01000, `zone` 0.00000.

Rollout throughput ranged from 78.36 to 148.07 decisions/s with mean 100.52. Timed validation windows totaled 1288.83 s. Raw logs preserve each rollout's value loss, clip fraction and explained variance.

## Checkpoint and launcher audit

Each run recorded 150 complete rollouts and eight validation groups of 20 episodes on seeds 200000–200019. The offline audit loaded 31 checkpoints per option, steps 0 through 150,000 in increments of 5,000. It verified all 186 model, VecNormalize, and resume-state file hashes, model timestep counters, optimizer state, seed cursors, and finite normalization data. Steps 5,000 through 150,000 had nonempty optimizer state. Both final snapshots held 36 observation dimensions and 13 optimizer state entries. Their observation and return running-stat counts were 150,008.0001 and 150,000.0001. The final discounted-return running mean and variance were −0.547285 and 1.778305 in A, and −0.303746 and 1.860921 in B. Both runs recorded zero training faults, zero worker restarts, and zero validation faults. [Checkpoint audit](../results/task13-9-detached/checkpoint-audit.json)

Both options wrote completion markers after evaluation. The last phase message was **evaluate b** at 11:57:11 Istanbul time. The launcher redirected chart output to chart.log, which contains the traceback from importing Matplotlib. The shell's exit-on-error setting made the detached container exit with code 1 at 11:58:16, before logging **complete all**. No train or validation step was skipped or failed. The pip probe found no usable Matplotlib distribution with the original container's network disabled. Only the chart phase was replayed, in a disposable container, with a dependency-free export fallback. It produced CSV and text from the saved JSONL. The PNG remains unavailable. The original exited container and error log were preserved. [Original phase log](../results/task13-9-detached/launcher.log) · [Original chart error](../results/task13-9-detached/chart.log) · [Chart-only replay](../results/task13-9-detached/chart-only-replay.log) · [Learning curves CSV](../results/task13-9-detached/learning-curves.csv) · [Plain-text curves](../results/task13-9-detached/learning-curves.txt)

## Goal proximity, paths and reward interpretation

The validation export contains all 320 saved episodes. Exact closest goal distance and fraction of simulated time inside the 0.30 m goal radius are unavailable for every episode. The saved rows contain total path length, episode return, mean action, outcome and decision count. They omit position samples and timestamps relative to the goal. For strict successes, the swept detector certifies reaching the tolerance radius, which bounds the closest distance at 0.30 m or less along the detected segment. It terminates on the first eligible entry, so post-entry dwell is outside this experiment's protocol. Individual validation reward terms are unavailable. The smoke tables report decision-weighted mean absolute training terms. [Per-episode validation CSV](../results/task13-9-detached/validation-episodes.csv)

A timed out on every validation seed at every checkpoint. At 150,000 decisions its mean path was 19.727 m, with a range of 19.492 to 19.833 m and a mean absolute proposed action of 0.948. The untrained A path averaged 0.202 m. Sustained movement late in A is established. An orbit around the goal or any specific trajectory shape is a hypothesis. At B's last checkpoint, 15 episodes ended at the goal and five at the lower boundary. Its mean path was 8.367 m, ranging from 7.800 to 9.107 m. The straight-line reference averaged 3.958 m across all 20 episodes and ended early in 12 collisions, so this aggregate cannot establish B's path efficiency. At 125,000 B reached 16 goals and at 150,000 it reached 15 on the same validation seeds.

Progress was the largest mean absolute training term, about 49% of the sum in A and 38% in B. Action change was second at about 31% and 28%. The terminal goal bonus averaged 0.01130 per training decision in B and was zero in A. These run-wide averages dilute rare terminal penalties and do not establish what caused action saturation. One hypothesis is that the progress and action-change terms can favor sustained motion with little variation without producing a strict goal event. Another is that the small lower-altitude margin interacts with vertical requests even at scale 0.25, as seen in late B boundary outcomes. Before tuning in Task 13.10, measure time-resolved goal-relative trajectories, segment minimum distance, dwell under an explicit termination convention, per-term validation rewards, and action saturation by axis. Additional independent training seeds would be needed to assess variability. These 150,000-decision curves are descriptive and provide no thesis-level conclusion.

## Regression and artifact checks

The offline Task 5 runner passed 152 Python tests, both read-only integration cases and all 15 Gazebo checks in 30 seconds. The full benchmark unit suite passed 94 tests, including its four bounded CartPole fixtures. The two suites passed 246 tests total. Of those, 242 were run in the earlier no-training pass, compared with 236 before Task 13.9. The prior crash test recovered the 1,000-decision checkpoint after SIGKILL and finished at 2,000 decisions. Neither completed S1 run was restarted or evaluated again. The retained detector probes matched expectations in 52/52 fixture and 15/15 validation trials. The v2 replay reproduced all six traces exactly across five resets, with 0.0 m maximum deviation for both X3 and obstacle poses.

The initial PPO A attempt ran through the first 1,000 decisions, then was stopped once a record-writing error was identified. The writer printed JSON to stdout instead of writing to its open file. The original logs and artifacts are saved as the logging prototype. A later aborted A attempt reached 24,000 without a nonzero checkpoint. Both aborted attempts are separate from the finished A and B, which each started at step zero. All 353 pre-existing result files and three catalogs still match their recorded hashes.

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

For future runs, the [detached launcher](task13-9-resume-notes.md) uses eight CPU workers with periodic checkpoints. To reproduce only the table export from the finished logs, point the runner at the saved evidence. It attempts the PNG after writing the tables.

~~~bash
out="$PWD/results/task13-9-detached"
docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace:ro" -v "$out:/evidence" -v "$out/runtime/site-packages:/rl:ro" \
  -e PYTHONPATH=/workspace/src:/rl -w /workspace uav-avoidance-dev:task1 \
  /usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py chart \
  --runs /evidence/ppo-a /evidence/ppo-b --output /evidence/learning-curves.png
~~~
