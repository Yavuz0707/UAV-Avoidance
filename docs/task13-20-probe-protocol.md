# Task 13.20 environment v3 retraining probe

## Verbatim Task 13.16 gate

2. **Predeclared gate.** At 100k, require at least **25/50 strict successes for each seed in each family**, with neither strict-success counts falling below their corresponding Task 13.15 values nor total contact, boundary and zone endings exceeding those values. This means the S2 seed 1 floor is 33/50. Report the full failure breakdown and every seed. If any gate fails, pause and review before approving the full chain. The S5 branch starts directly from S1, while the historical S5 runs followed S2–S4. The historical comparison is descriptive. A later attribution study would require matched v1 branches under the same curriculum and budget.

## Approved execution

Run four independent replicas, **S2 and S5, training seeds 0 and 1**, with **100,000 training decisions per replica** and **eight CPU workers**. Sample **100% of training layouts from the current family**. Use fresh PPO initialization and fresh VecNormalize for each replica. The S1-start sentence in the quoted gate describes the original proposal. This probe uses no S1 pretraining or inherited checkpoint. The historical floors and ceilings in the gate still apply.

Use the **42-value observation v2 contract** in **environment v3**. The nominal start and goal are **0.55 m**, with the verified velocity warmup and unchanged lower-bound and terminal rules. Freeze C2 settings, including `z_action_scale=0.25`, progress weight `2.0`, slew `0.5`, MlpPolicy with separate 64×64 actor and critic, 125 rollout steps per worker, minibatches of 125, ten epochs, learning rate 0.0003, clip range 0.2, gamma 0.99, GAE lambda 0.95, entropy coefficient 0, value coefficient 0.5, and maximum gradient norm 0.5. Train with normalized observations and discounted rewards. Evaluate using the checkpoint's frozen observation statistics and raw rewards.

Evaluate the **untrained v3 policy at step 0** and the **50k and 100k checkpoints** deterministically on all **50 TUNING layouts 200000–200049** for the corresponding family. This protocol reserves no confirmation or test layout and includes no APF.

| Family | Training seed | Historical strict successes | Historical violation ceiling | Required strict successes at 100k |
| --- | ---: | ---: | ---: | ---: |
| S2 | 0 | 11 | 39 | 25 |
| S2 | 1 | 33 | 17 | 33 |
| S5 | 0 | 3 | 45 | 25 |
| S5 | 1 | 0 | 49 | 25 |

Record strict successes, contact, restricted-zone and flight-boundary endings, timeouts, and the share of lower-boundary endings among all scored episodes and among boundary endings. Preserve collapse at **≤20% strict success** and the final non_solving flag at **≥50% timeouts**. The final gate records each component separately. Summarize the observed 50k-to-100k direction and change in strict successes per replica. Two checkpoints provide an endpoint comparison with intermediate curve shape unmeasured. If the seeds disagree, report them separately and leave selection to the project owner. No budget extension or later chain is authorized.

## Effort, recovery and launch

For matched APF effort accounting, reserve **four replicas × 100,000 decisions = 400,000 training decisions**, across two seeds and two families, plus **600 planned TUNING episodes** including the four untrained references. Record completed and checkpointed decisions, logged rollout decisions including retries, completed evaluation episodes, and scheduler events for later wall-time accounting. Preserve incomplete evaluations separately from scored outcome tallies.

Use the Task 13.13 budget with a tolerance of three faults per attempt. Apply the 0.5% fault limit only from episode 50 and after the third fault has been exceeded. Count and journal every fault. Enable bounded same-layout startup retry before any action. The scheduler retries a failed replica once from the latest valid checkpoint, preserves a second failure and proceeds to the next replica.

A preflight close exposed a prepared-client PID file race. PID registration now uses the existing startup error and cleanup path, with the simulator startup and trajectories unchanged.

The launcher archives the committed source and existing offline runtime in a read-only snapshot. It records the snapshot path, source commit, protocol checksum and image ID in `results/task13-20-v3-probe/launch.json`. The detached container writes only to its evidence directory. Save atomic checkpoints every 5,000 decisions together with model and optimizer state, VecNormalize, RNG state and the episode cursor. Recovery uses the same snapshot, avoids repeating finished replicas and restarts unfinished simulator episodes from saved cursor state.

Training alone is estimated at **1 h 43 min to 2 h 01 min** at 55–65 decisions/s. The planning reserve including validation, checkpointing and startup is **3 hours**.

```bash
bash scripts/run_task13_20_probe.sh --verify
bash scripts/status_task13_20_probe.sh
```

Rerun the launch script to resume after an interruption. To stop the probe container, use `bash scripts/run_task13_20_probe.sh --stop`.

[Environment v3 inference report](task13-19-env-v3-inference.md) · [Task 13.17 registered probe](task13-17-probe-protocol.md)
