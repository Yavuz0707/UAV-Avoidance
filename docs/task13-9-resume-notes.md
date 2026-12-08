# Task 13.9 detached smoke runs

## Aborted attempt

The original A run logged 24,000 decisions before shutdown and saved only its step-0 checkpoint. B never started in that attempt. The aborted attempt, its earlier logging prototype, and all original evidence remain at [results/task13-9-2cCmiRhT](../results/task13-9-2cCmiRhT/). The new supervisor uses a separate directory. The aborted attempt does not count toward either new 150,000-decision run.

## Launch, status and stop

From the checkout in Ubuntu WSL with Docker Desktop running:

```bash
bash scripts/run_task13_9_smoke.sh
bash scripts/status_task13_9.sh
bash scripts/run_task13_9_smoke.sh --stop
```

The launcher runs a named, offline CPU container detached from the caller. Closing WSL terminals or the Codex session does not stop it. After an explicit stop, crash or reboot, start Docker Desktop and rerun the launch command. An already-running container is reused. Completed options are skipped. If both options finished but the chart was interrupted, the launcher can regenerate it on restart. Stopping targets only the Task 13.9 container. Docker terminates its simulator workers with it, including paused spare servers. Check the status command after stopping.

Evidence is under `results/task13-9-detached/`. Start with `events.log`, `launcher.log`, and `ppo-a/train.log` or `ppo-b/train.log`. Each option writes `rollouts.jsonl`, `validation.jsonl`, `attempts.jsonl`, configuration, and checkpoint manifests there. An incomplete JSONL row may survive a crash. Readers skip malformed rows and a repeated step in rollout evidence selects the latest record for the chart. Inspect the attempt journal when calculating aggregate statistics after a restart.

A uses scale 1.0 and B uses 0.25. Both train on S1 static training layouts with seed 0 and eight CPU workers. The networks are unchanged. Each experiment uses 125 steps per worker per rollout and minibatches of 125. Checkpoints are written at step 0 and every 5,000 decisions. The untrained policy and each 25,000-decision checkpoint are evaluated on 20 fixed validation seeds (200000–200019). Two validation workers are used while the training workers are paused between rollouts to limit memory use. The post-training replay fills any missing validation rows and runs the straight-line reference. The test split remains sealed.

## Checkpoint recovery

Each checkpoint contains the PPO model and optimizer, VecNormalize statistics, current timestep, per-worker seed and layout cursor, fault and restart counters, and Python, NumPy and PyTorch RNG states. Files are flushed in a temporary directory before publishing the directory by an atomic rename. A crash before the rename leaves the previous checkpoint available. Checksum validation precedes loading. The last three recovery checkpoints and every validation checkpoint are kept in the active directory. Older intermediate checkpoints are moved to `older-checkpoints/` so the history remains accessible. Only load checkpoint files produced by this local workflow.

Restart resumes at the latest committed optimizer update. Work after that checkpoint may be repeated. Active Gazebo dynamics, partial episodes, and spare server state cannot be restored. Each worker advances to the next episode index from the saved cursor and starts that episode from its deterministic initial state. The running normalization statistics are restored, while each newly started episode resets its discounted return accumulator. Therefore subsequent observations, gradients, metric rows and timings can differ from an uninterrupted run, even though the saved weights, optimizer, RNG and timestep are restored. A resumed run is not evidence of bit-identical training.

The offline kill/restart integration test uses a separate output directory and does not inspect either production run:

```bash
bash tests/task13-9-crash-resume.sh
```

Use the runtime directory shown in the launcher as the optional argument if running the test against an independently staged runtime.

The crash test passed on the existing offline CPU image. The training container was killed with SIGKILL after the 1,000-decision checkpoint and exited 137. A fresh container loaded that checkpoint and finished at 2,000 decisions. The benchmark unit suite also passed all 94 tests. These checks verify recovery and existing benchmark behavior.

## Runtime estimate

Allow roughly one to two and a half hours for both options on this host. The stopped run logged approximately 95–108 decisions/s late in its first 24,000 decisions, with lower throughput early on and separate costs for checkpoint validation. The estimate is not a measured full-run duration. Full PPO and validation results have not been verified.
