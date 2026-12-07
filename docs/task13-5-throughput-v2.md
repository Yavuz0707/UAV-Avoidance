# Task 13.5 exact completion and simulator workload

The [X3 control adapter](../src/uav_avoidance/adapters/x3_control.py) was profiled in offline, headless Gazebo Sim 8.15.0 with DART. The copied world uses the Task 13.4 lean plugin set, uncapped pacing, and the same 4 ms step and stock X3 configuration. Each decision advances 25 steps (100 ms simulated) unless the comparison explicitly uses 50 steps. All measurements preserve the 25 ms setpoint delivery interval. The stock controller's command-application tick remains unverified.

## What a completion message proves

The default `full` mode uses `/world/<name>/stats`. Its message must be fresh relative to the request and show the exact requested iteration and simulation time with the paused flag set. The adapter then requires a pose at exactly that timestamp. Gazebo 8.15.0 hardcodes the world statistics transport publisher to 10 messages per second. The runner publishes clock and statistics before updating systems. The clock therefore identifies a simulation timestamp, while the pose publisher is throttled and can omit an interior tick. Neither message contains the paused flag or the iteration count. The WorldControl callback queues its request and returns a Boolean. It does not wait for the physics batch to complete. [Gazebo 8.15.0 runner source](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/SimulationRunner.cc)

The `light` mode uses the clock as a trigger and SceneBroadcaster's `SerializedStepMap.stats` as the completion proof. It checks paused state, the exact expected iteration, and an exact time increment of 4 ms per step. The pose check is identical to full mode. The default light source is the read-only `/state` service. It may need a state retry while the last physics iteration finishes. The alternative `state_source="topic"` uses a persistent subscription to the `/state` topic and one decision request. Both audit against full statistics every 100 completed step batches by default. The module rejects `off` because acknowledgment alone cannot certify the observation. [Gazebo 8.15.0 SceneBroadcaster source](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/scene_broadcaster/SceneBroadcaster.cc)

The `state_hertz` setting belongs to SceneBroadcaster and configures the state topic only. In Gazebo 8.15.0 its paused frequency is half the configured running frequency. The world statistics publisher has no exposed equivalent rate setting in the inspected source.

## Completion signal measurements

The instrumented 25-step stock run averaged 203.52 ms per decision. The service acknowledgment itself took 0.56 ms, followed by 100.60 ms to the target clock and 76.45 ms from that clock to paused statistics. The uncapped run averaged 100.61 ms per decision. Its acknowledgment took 0.46 ms, the target clock followed after 5.20 ms, and paused statistics followed another 69.03 ms later. World statistics arrived about every 100.61 ms in the uncapped run. Transport acknowledgment was a small part of the wait.

| Evidence available to the client | Certifies exact paused boundary? | 25 steps, sim s/wall s | 50 steps, sim s/wall s |
| --- | --- | ---: | ---: |
| WorldControl Boolean acknowledgment | No. It confirms that the request was queued. | 3.83¹ | 7.68¹ |
| Clock at target timestamp | No. It has no pause or iteration fields. | 3.19¹ | 5.71¹ |
| Pose at target timestamp | No. It has no pause or iteration fields and may skip ticks. | 2.47¹ | 4.50¹ |
| Full, paused world-statistics topic and exact pose | Yes, with the exact iteration, time, and pose checks. | 0.994 | 1.984 |
| Light, clock followed by state service and exact pose | Yes, with the same checks on the state reply. | **2.827** | **3.983** |
| Light, clock and subscribed state topic at 120 Hz configured and exact pose | Yes, with the same checks on state and a single decision request. | **2.175** | **3.878** |

¹ Rate obtained by dividing the simulated advance by mean time from decision start to the indicated signal in an uncapped full-mode run. These are signal-arrival equivalents. The incomplete signals were never used as stand-alone control modes.

The pose publisher returned only 20 interior timestamps during one paced 100-step batch, compared with 99 distinct interior clock timestamps. Both streams produced data well before the actual pause at 400 ms. The live fault probe requested 25 steps and injected 24 or 26 through the control service. Light mode timed out at 96 ms in the missed-step case and raised an overshoot error at 104 ms in the extra-step case. Both rejected the observation. All six uncapped mode and batch-size combinations matched the 16-sample Task 13.3 reference at 0 m deviation.

At ten workers, subscribed state mode reached 205.08 decisions/s with 57.0% WSL CPU idle and 5.48 GiB minimum available RAM. It kept 0 m trajectory deviation and passed the isolation probe. This is a verified one-request option. The service variant reached 206.99 decisions/s in the comparable pilot and was used for the sustained policy run. It needs a read-only state request in addition to WorldControl, with occasional retries. Sustained behavior with the topic source is **not verified**.

## Scaling and learner headroom

These measured short pilots used verified light service mode, with independent Transport partitions in one network-disabled container. For each worker, a seed-42 reference replay ran alongside the others. An isolation probe sent forward Twist to only one partition and zero to the others. Host idle percentage is the aggregate idle fraction over the throughput window. CPU usage per worker includes its simulation process group and Python driver, with 100% corresponding to one logical CPU. RSS is sampled and the total sums the workers' sampled peaks.

| Workers | Aggregate sim s/wall s | Mean sim s/wall s per worker | CPU % per worker | CPU % total | RSS per worker | RSS total | WSL idle CPU / minimum available RAM | Isolation / max deviation |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 4 | 10.799 | 2.704 | 60.5–61.0 | 243.4 | 197.0–198.6 MiB | 0.77 GiB | 83.0% / 6.19 GiB | Pass / 0 m |
| 6 | 14.398 | 2.403 | 68.8–69.8 | 415.9 | 198.7–199.9 MiB | 1.17 GiB | 72.8% / 5.94 GiB | Pass / 0 m |
| 8 | 17.116 | 2.143 | 74.9–76.3 | 604.4 | 198.8–199.4 MiB | 1.56 GiB | 60.5% / 5.76 GiB | Pass / 0 m |
| **10** | **20.699** | **2.073** | **73.6–74.4** | **741.2** | **198.9–200.1 MiB** | **1.95 GiB** | **50.5% / 5.51 GiB** | **Pass / 0 m** |
| 12, staggered retry | 18.623 | 1.557 | 81.1–86.0 | 1011.8 | 199.9–200.7 MiB | 2.35 GiB | 31.6% / 5.32 GiB | Pass / 0 m |

The first 12-worker launch returned `ReadTimeoutError: No qualifying X3 statistics before the deadline` for one worker while pausing, and the other workers left the barrier. The retry staggered startup by 200 ms and passed. Ten workers gave the highest observed rate while leaving more than 25% idle WSL CPU and 1.5 GiB available RAM. That is the headroom of the measured simulator workload.

## Policy workload and reset protocol

The [policy workload](../tests/x3-policy-load.py) uses an untrained CPU actor/critic with a 20-float input, two 64-unit layers, and one PyTorch thread. A persistent Unix socket connects each Gazebo driver to a separate policy container using the existing CPU benchmark image. The short shared-server test at ten workers reached **193.03 decisions/s** over 25.053 wall seconds. The service handled 4,836 observations, with a mean inference group size of 1.318 and mean CPU inference time of 0.456 ms per group. The perturbation used small horizontal and yaw setpoints and zero commanded Z. No environment wrapper was introduced.

The sustained protocol uses a 300-decision episode at each worker, followed by `reset.all`, session reopen, verification of time/iteration zero, and the same warmup to the Task 13.3 hover sample. Each completed reset compares the absolute timestamp, position, and stored quaternion with that reference. In the first launch, an equality check compared a quaternion tuple with a JSON list, so it rejected every worker even though the position deviation was zero. The retry normalizes the container types and keeps exact numeric agreement as the check. The failed result is archived with the other new evidence.

## Sustained run and episode lifecycle

The shared-policy run completed **838.865 wall seconds** and **147,010 decisions** at **175.25 decisions/s**, including reset and warmup. Each of ten workers completed 50 verified resets, for 500 total. The 490 complete 300-decision episodes measured **175.94 decisions/s** aggregate, or a mean of **17.05 wall seconds per episode per worker**. Reset, session reopen, and warmup together took **1.132 s mean**, **1.107 s median**, and **1.380 s p95**. Every reset reproduced the stored hover pose and timestamp exactly. Model and motor internals were **not verified**.

The first complete minute averaged 180.12 decisions/s and the last complete minute averaged 178.60 decisions/s, a 0.84% decrease. The 13 complete minutes ranged from 170.52 to 181.27 decisions/s. All ten servers exited with code 0 and logged no warnings or errors. No boundary check failed; full world statistics were audited every 100 batches. The shared policy received 147,010 observations, with 0.517 ms mean CPU inference per group, 1.244 observations per group, and 2.226 ms mean request-to-reply latency across workers.

The sum of driver and Gazebo sampled RSS grew from 1.944 to 1.971 GiB, a 27.4 MiB increase, and peaked at 1.975 GiB. The runner retains measurement records during execution, so this delta does not isolate a server memory leak. The minimum WSL available RAM was 5.33 GiB, and the measured mean WSL idle CPU fraction was 47.0%. WSL reported 3,187.199 MHz throughout the samples. The guest frequency did not expose changes in physical CPU clocks, so thermal throttling is **not verified** directly.

## Inference layout and budget

A short run with one dedicated one-thread PyTorch service per simulator reached **197.40 decisions/s**, compared with **193.03 decisions/s** for the shared server. Mean per-worker inference round trip was 0.825 ms with dedicated services. Minimum WSL available RAM was 4.10 GiB with dedicated services and 5.33 GiB with the shared server. These are single short trials. The shared layout is the sustained baseline.

The synthetic PPO workload used a 2,048-sample buffer, minibatches of 256, and one CPU thread. Across 40 timed minibatches, the update averaged **1.279 ms**, with a median of **1.154 ms**. Ten passes over one buffer are projected at **0.10236 s**. The loop executed PPO-style forward, backward, gradient clipping, and Adam work with zero learning rate. A parameter comparison confirmed that every weight stayed unchanged.

| Workload | Measured or projected | Wall result |
| --- | --- | ---: |
| Sustained simulator and shared inference, including resets | Measured | 175.25 decisions/s |
| Complete episodes, including resets | Measured | 175.94 decisions/s |
| Synthetic learner fraction, serial 10-epoch assumption | Projected | 0.87% |
| 100,000 decisions | Projected | 0.159 h |
| 500,000 decisions | Projected | 0.796 h |
| 1,000,000 decisions | Projected | 1.593 h |
| 2,000,000 decisions | Projected | 3.185 h |
| 2,500 evaluation episodes × 30 simulated seconds | Projected | 1.184 h |

The rollout basis is the 490 completed episodes. Training projections add 0.10236 wall seconds per 2,048 decisions. Evaluation uses the measured reset-inclusive rollout rate and adds no learner updates. Real learner contention, rollout packing, checkpointing, telemetry volume, GPU benefit, policy trajectory determinism, and generalization to other worlds are **not verified**.

Use **ten isolated uncapped workers, 25 substeps, light state-service verification, shared CPU inference, and a full audit every 100 batches** as the measured sustained baseline. Retain full verification as the default debug mode and keep the exact single-request state-topic option when a single decision request is required. Keep the 4 ms step.

## Reproduction

From the repository root in WSL, create a fresh evidence directory and use the existing CPU images. Run timing workloads serially outside the sustained measurement window.

```bash
out=$(mktemp -d results/task13-5-XXXXXXXX)
probe() {
  docker run --rm --pull=never --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    --mount "type=bind,source=$PWD/$out,target=/evidence" -w /workspace \
    -e PYTHONPATH=/workspace/src -e GZ_IP=127.0.0.1 \
    uav-avoidance-dev:task1 timeout --kill-after=5s 110s \
    /usr/bin/python3 -Bu tests/x3-throughput-v2.py "$@"
}
probe fault --output /evidence/fault.json
probe signals --variant stock --verification full --batches 45 --output /evidence/signals-capped-full25.json
for steps in 25 50; do
  probe signals --verification full --substeps "$steps" --batches 70 \
    --output "/evidence/signals-uncapped-full$steps.json"
  probe signals --verification light --substeps "$steps" --batches 90 \
    --output "/evidence/signals-uncapped-light$steps.json"
  probe signals --verification light --state-source topic --state-hertz 120 \
    --substeps "$steps" --batches 90 --output "/evidence/signals-uncapped-topic$steps.json"
done
for workers in 4 6 8 10; do
  probe scale --instances "$workers" --output "/evidence/scale-$workers.json"
done
probe scale --instances 12 --launch-spacing .2 --output /evidence/scale-12-retry.json
probe scale --state-source topic --state-hertz 120 --instances 10 --launch-spacing .15 \
  --output /evidence/scale-topic.json
```

For the sustained shared-policy run, create a private writable Unix-socket directory and bind it into both containers as `/ipc`. In the existing reinforcement learning CPU image with the checkout and evidence mounted at the paths above, start `python -Bu tests/x3-policy-load.py serve --clients 10 --output /evidence/mlp-sustain.json`. Once `/ipc/policy.sock` exists, run the live Gazebo driver in the CPU development image with the same checkout/evidence mounts and `/usr/bin/python3 -Bu tests/x3-throughput-v2.py sustain --instances 10 --seconds 600 --minimum-resets 50 --launch-spacing .1 --policy-socket /ipc/policy.sock --output /evidence/sustain.json`. Use a container timeout that allows the 50th reset after the minimum 600 s measurement window. The `policy` phase instead measures a continuous feed for a configured interval and does not reset between episodes. One-process-per-worker inference uses ten `serve --clients 1` processes with distinct `--address /ipc/policy-N.sock` values and the driver receives `--policy-socket '/ipc/policy-{index}.sock'`.

Use the same CPU benchmark image and `python -Bu tests/x3-policy-load.py update --output /evidence/learner-load.json` to reproduce the synthetic update estimate. From the recorded evidence directory, `sha256sum -c SHA256SUMS` verifies the original measurements.

## Test and preservation results

The offline Task 5 suite passed 123 core unit tests, including eight new completion checks, both passive read-only integration cases, and all 15 Gazebo regression checks. The benchmark suite passed 73 tests and skipped four CartPole checkpoint tests whose fixture would train PPO. The no-training total is 196 Python tests passed, with four skipped.

The 191 pre-task result files, including all 173 named in the task and the Task 13.4 evidence, plus `scenarios/catalog.json`, retained their checksums. No original world, X3 asset, Docker settings, or physics step changed. No training, Gymnasium environment, or collision logic was added.
