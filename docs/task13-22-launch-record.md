# Task 13.22 approved full-chain launch record

Recorded 2026-12-22 UTC before any chain training.

Executable source commit: `1624b73e31aabd78df86fd141299f38d84c793bb`.
The launcher snapshots the current HEAD containing this launch record. The executable tree is identical to the source commit above. The exact launch-record HEAD and source snapshot are persisted in the run manifest after this file is committed.

Snapshot path: `/home/yavuz/.local/state/uav-avoidance/task13-22/snapshot`.
Evidence and launch manifest: `results/task13-22-full-chain/` and its `launch.json`.

## Approved fixed schedule

Use environment v3 with **0.55 m start and goal**, the 42-value observation v2 contract and frozen C2 settings. Vertical scale is **0.25**, progress weight **2.0** and per-component slew **0.5**. Use eight CPU workers and sequential training seeds **0, 1, 2, 3 and 4**. Each S1 begins with fresh PPO and VecNormalize. Later stages inherit the same seed's verified model, optimizer, normalization and RNG state. No safety layer or action filter is configured.

| Stage | Decisions per seed | Current-family weight | Earlier-family weights | Evaluation times |
| --- | ---: | ---: | --- | --- |
| S1 | 150k | 100% | — | 50k, 100k, 150k |
| S2 | 100k | 50% | S1 50% | 50k, 100k |
| S3 | 100k | 50% | S1 and S2 25% each | 50k, 100k |
| S4 | 100k | 50% | S1–S3 one sixth each | 50k, 100k |
| S5 | 150k | 50% | S1–S4 12.5% each | 50k, 100k, 150k |
| X1 | 50k | 50% | S1 50% | 50k |

X1 runs after the five main chains and branches independently from each seed's S1 150k checkpoint. Use the existing seeded family sampler. Train for at most **3.25M planned decisions** with fixed stage budgets and no extensions.

Each evaluation is deterministic on **TUNING seeds 200000–200019**, with frozen observation normalization and raw rewards. Evaluate every family seen so far, including earlier families for retention. Evaluate S1 and X1 in the separate branch. The schedule contains **190 groups and 3,800 planned scored episodes**. The runner saves per-layout outcomes, terminal identities, lower-boundary share, model hashes and position, altitude and goal-distance traces. At stage end it flags collapse at ≤20% strict success for each measured family and non_solving at ≥50% timeouts for the stage's current family. Flags do not alter the schedule. Confirmation and test layouts are outside the schedule. This run includes no APF.

## Faults, recovery and operation

Tolerate three counted infrastructure faults per attempt. Apply the 0.5% threshold only from 50 completed episodes and once the absolute allowance is exceeded. Enable one bounded same-layout startup retry before the first action. Keep all infrastructure events separate from scored outcomes. The scheduler retries a failed stage once from saved state, then records failed_twice and blocks its dependent stages. An incomplete evaluation remains in its log and is not a scored complete group.

Save atomic 5k checkpoints with model and optimizer, VecNormalize, curriculum stage and family weights, RNG, and the episode cursor. Resume from the same frozen snapshot with saved checkpoints, without reopening complete stages or validated evaluation groups. Simulator episodes that were active at interruption restart from saved cursor state. The snapshot verifies copied runtime files and records the image and digests. The container runs detached, offline and read-only except for its own result storage. Chart generation is outside the training process and cannot affect the launcher exit status.

```bash
bash scripts/run_task13_22_full_chain.sh --verify
bash scripts/status_task13_22_full_chain.sh
bash scripts/run_task13_22_full_chain.sh --stop
```

For recovery use `bash scripts/run_task13_22_full_chain.sh`. Stop uses the container's graceful shutdown timeout and preserves the evidence directory. The planning estimate is **22 hours from launch**. The one-time launch verification checks that the detached container remains alive and that the scheduler and first replica are logging.

[Approved full-chain plan](task13-21-full-chain-plan.md) · [Frozen v3 configuration](task13-21-frozen-config-v3.md)
