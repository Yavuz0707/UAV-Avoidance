# Task 13.10 sweep launch and resume notes

The sweep uses the [pre-registered S1 protocol](task13-10-tuning-protocol.md). The protocol was committed before any sweep training. This report records saved-checkpoint diagnostics and launcher verification. It contains no sweep result, ranking, confirmation experiment, or test-split evaluation.

## Launch, status and stop

Run from the checkout in Ubuntu WSL after Docker Desktop starts. The launcher reuses the Task 13.9 runtime cache and existing images.

~~~bash
bash scripts/run_task13_10_sweep.sh
bash scripts/status_task13_10.sh
bash scripts/run_task13_10_sweep.sh --stop
~~~

Docker owns the detached CPU container and does not require the calling terminal. The launcher uses one replica at a time and saves under results/task13-10-sweep/. The active replica writes to its replica.log, rollouts.jsonl and validation.jsonl. The top-level events.log and launcher.log hold scheduler output. The status command reports the latest checkpoint and evaluation, faults, possible orphan Gazebo processes and a planning estimate based on 55 minutes per replica. The allocation is twelve replicas and approximately 11 hours from launch. This is a planning estimate for the original allocation, not a measured duration.

The stop command targets only the Task 13.10 container. Docker shuts down its PID namespace, including prepared Gazebo servers. Check status after stopping. After a crash, stop or reboot, start Docker and rerun the launch command. Completed replicas are skipped and incomplete training reloads the last atomic 5,000-decision checkpoint. An unfinished evaluation group is replayed from its saved model. If a simulator fault threshold trips or a checkpoint is unusable, preserve the partial evidence and review the replica log before resuming. The training checkpoint keeps the model, optimizer, VecNormalize statistics and seed cursor. Active Gazebo episodes are restarted at the next layout seed, so post-resume histories can differ. The current production sweep has not been interrupted to test its own resume path.

At the end, scheduled tuning observations are exported to CSV and text. PNG rendering is optional. No selection or confirmation is performed by the launcher.

## Saved checkpoint diagnostics

The offline diagnostic container replayed the saved Task 13.9 A and B checkpoints at 100,000, 125,000, and 150,000 decisions on validation seeds 200000–200019, with deterministic actions, frozen observation normalization and eight workers. No model training occurred in the replay. All 120 outcomes matched the original logs, with zero simulation faults. Automatic resets and background preparation stayed on each worker's explicitly assigned seed.

The recorder logs simulation time, goal distance and altitude at each decision. It computes closest approach and time inside spheres over the piecewise-linear 4 ms segments, clipped at the first terminal event. The near-goal radius is twice the 0.30 m goal radius. At goal entry, sub-nanosecond positive roundoff in the measured dwell is zero at reporting precision. Post-arrival dwell is outside the episode protocol. Saturation uses the strict threshold |a| > 0.95 on proposed normalized action by axis, pooled across measured decisions. Signed and absolute per-term reward sums, terminal events and per-decision vertical commands are retained.

| Option / decisions | Strict successes | Min / median / max closest distance (m) | Mean / max near-band dwell (s) | Episodes in near band | X / Y / Z saturation | Lowest altitude (m) |
| --- | ---: | --- | --- | ---: | --- | ---: |
| A / 100,000 | 0/20 | 0.773 / 0.823 / 0.981 | 0 / 0 | 0/20 | 92.0% / 87.6% / 79.8% | 0.454395 |
| A / 125,000 | 0/20 | 0.813 / 0.881 / 0.972 | 0 / 0 | 0/20 | 93.2% / 89.4% / 87.2% | 0.454395 |
| A / 150,000 | 0/20 | 0.694 / 0.815 / 0.937 | 0 / 0 | 0/20 | 93.5% / 90.0% / 85.3% | 0.454395 |
| B / 100,000 | 7/20 | 0.300 / 0.367 / 0.636 | 3.652 / 12.274 | 18/20 | 53.4% / 60.0% / 45.6% | 0.378410 |
| B / 125,000 | 16/20 | 0.300 / 0.300 / 0.391 | 2.498 / 16.265 | 20/20 | 80.7% / 56.1% / 49.8% | 0.370000 |
| B / 150,000 | 15/20 | 0.300 / 0.300 / 0.664 | 0.615 / 1.462 | 18/20 | 95.0% / 65.8% / 59.0% | 0.370000 |

A timed out in all 60 replays. Across its checkpoints, 85.1%–90.6% of recorded post-action samples were more than 1 m from the goal and mean path lengths were 19.69–19.73 m. This supports sustained travel away from the goal. The traces give no evidence of lingering in the near-goal band or hovering in place. A trajectory shape outside the band was not verified.

The five B lower-boundary endings at 150,000 matched the original seeds. Their altitude dropped by 0.092–0.100 m over the last ten decisions. The individual commands and event times are retained.

| Seed | Exit time (sim s) | First of last ten / terminal altitude (m) | Mean proposed z, last ten | Mean sent z (m/s), last ten | Terminal goal distance (m) |
| ---: | ---: | --- | ---: | ---: | ---: |
| 200001 | 14.443 | 0.467 / 0.370 | −0.575 | −0.072 | 0.389 |
| 200005 | 14.599 | 0.462 / 0.370 | −0.691 | −0.086 | 0.382 |
| 200011 | 13.819 | 0.462 / 0.370 | −0.775 | −0.097 | 0.471 |
| 200012 | 13.561 | 0.470 / 0.370 | −0.618 | −0.077 | 0.651 |
| 200015 | 13.793 | 0.467 / 0.370 | −0.724 | −0.090 | 0.664 |

Mean absolute progress reward was the largest measured component at all six checkpoints. At 150,000 it was 0.03765 per decision in A and 0.04351 in B. A recorded no goal bonus at that checkpoint and B averaged 0.02593 per decision. These are descriptive measurements. They do not identify a causal effect of any reward or control setting. All reward, slew, and vertical scale choices are advisor-unconfirmed. [Diagnostic summary](../results/task13-10-diagnostics/summary.json) · [Checkpoint A traces](../results/task13-10-diagnostics/a/) · [Checkpoint B traces](../results/task13-10-diagnostics/b/)

## Verification and replay

The one-time launch check at 14:56 Istanbul time on December 8, 2026 found the offline container running C0 seed 0, with its step-zero checkpoint, a nonempty replica log, and zero detected orphan Gazebo processes. No later sweep state was inspected. The allocation-based finish estimate was 01:56 Istanbul time on December 9. The optional chart dependency was absent in the offline CLI smoke test, which exited successfully with CSV and text. [Launch record](../results/task13-10-diagnostics/sweep-launch.txt)

The scoped check passed 152 core and 94 benchmark tests, excluding five pre-existing sealed fixtures and four training-dependent CartPole fixtures. The initial unfiltered core run had already run those legacy sealed generator checks in memory, including one read to verify the previous sealed manifest digest. The regression was rerun with all five excluded. No sealed world was simulated and no sealed example was provided to a policy. Neither diagnostics nor the sweep uses the sealed or confirmation layouts. No manifest was edited.

Both read-only integrations and all 15 passive Gazebo checks passed. Exact control boundary tests passed. The detector matched 52/52 fixture and 15/15 legacy validation outcomes. The generator repeat reproduced both vehicle and moving-obstacle positions with 0.0 m maximum deviation over five resets. All 30 prepared/fresh cases matched observations, timestamps and rewards with 0.0 m maximum position deviation. The injected worker-crash probe replaced one worker and left zero Gazebo orphans. The 353 earlier result files, three catalogs and 275 Task 13.9 report artifacts retained their recorded hashes. [Verification evidence](../results/task13-10-diagnostics/)

To reproduce only the six saved-checkpoint diagnostics, use a new output directory:

~~~bash
saved="$PWD/results/task13-9-detached"
out=$(mktemp -d "$PWD/results/task13-10-replay-XXXXXXXX")
docker run --rm --init --pull never --network none --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace:ro" -v "$saved:/saved:ro" -v "$out:/evidence" \
  -v "$saved/runtime/libfunctional-ledger.so:/plugin.so:ro" \
  -v "$saved/runtime/site-packages:/rl:ro" -e PYTHONPATH=/workspace/src:/rl -e GZ_IP=127.0.0.1 \
  -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
  -w /workspace uav-avoidance-dev:task1 /usr/bin/python3 -Bu tests/task13-10-sweep.py \
  diagnose --saved /saved --output /evidence --near-goal-multiplier 2
~~~

## December 8–9 fault-threshold incidents

| Replica | Failure time (UTC) | Evidence |
| --- | --- | --- |
| C1 seed 0 | December 8, 12:55:18 | The first replica log reports one fault in four tracked episodes after the 2,000-decision row. The same replica completed on a later attempt. |
| C2 seed 1 | December 9, 08:07:20 | The last full rollout was at 1,000 decisions. The failed-attempt summary recorded 1,960 actual decisions, one fault, and zero worker restarts. The replica log reports one fault in three tracked episodes. |

The original worker protocol returned fault details through its pipe. The trainer kept periodic rollout totals, and the vector raised the budget exception before the next rollout could be written. Gazebo logs were kept in temporary directories. The stopped container retained a world directory timestamped 08:07:16 UTC during the second incident, with empty Gazebo, paused-pose and active-tick files. No surviving exception or process exit status tied that directory to the counted fault. The original simulator error is **not verified for either incident**. [Incident transcripts and recovered log index](../results/task13-10-incidents/)

The sweep now appends fault reasons, operation, worker or partition identity, layout identity, and any available Gazebo log tail to each replica's worker-faults.jsonl before cleanup or recovery. The budget exception also names the latest counted fault. The fault ceiling and registered experiment settings are unchanged. The status command reports the failed attempt's fault count and the latest captured fault when available.
