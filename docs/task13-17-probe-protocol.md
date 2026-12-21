# Task 13.17 observation v2 probe protocol

## Verbatim Task 13.16 gate

2. **Predeclared gate.** At 100k, require at least **25/50 strict successes for each seed in each family**, with neither strict-success counts falling below their corresponding Task 13.15 values nor total contact, boundary and zone endings exceeding those values. This means the S2 seed 1 floor is 33/50. Report the full failure breakdown and every seed. If any gate fails, pause and review before approving the full chain. The S5 branch starts directly from S1, while the historical S5 runs followed S2–S4. The historical comparison is descriptive. A later attribution study would require matched v1 branches under the same curriculum and budget.

## Approved execution

This probe uses training seeds **0 and 1** for **S2 narrow passage** and **S5 multiple threats**, with four independent runs of **100,000 decisions each**. Each run draws training layouts from **100% of its current family**. This approval specifies direct fresh initialization for both families. The S1-start sentence in the quoted gate describes the earlier proposal. No S1 initialization run or predecessor checkpoint is used in this probe. The historical floors and violation limits are retained as descriptive guardrails.

Use observation v2 with 42 values, a fresh PPO model and fresh VecNormalize for each family-seed pair. The existing 36-value checkpoints and normalization state are incompatible with these inputs. Use eight CPU workers and frozen C2 settings, including vertical scale **0.25**, progress weight **2.0**, slew **0.5**, MlpPolicy with separate 64×64 actor and critic, 125 steps per worker, minibatches of 125, 10 epochs, learning rate 0.0003, clip 0.2, gamma 0.99, GAE lambda 0.95, entropy coefficient 0, value coefficient 0.5, and maximum gradient norm 0.5. The frozen reward terms, physics, action contract and detector rules apply. Training normalizes observations and discounted rewards. Validation freezes paired observation statistics and uses raw rewards.

Evaluate each untrained policy at **step 0** and its checkpoints at **50k and 100k** deterministically on all **50 TUNING layouts 200000–200049** of the corresponding family. Use validation only for evaluation. The confirmation and test subsets are outside the protocol. No APF or safety filter participates.

| Family | Training seed | Historical strict successes | Historical maximum total contact, zone and boundary endings | Strict successes needed at 100k |
| --- | ---: | ---: | ---: | ---: |
| S2 | 0 | 11 | 39 | 25 |
| S2 | 1 | 33 | 17 | 33 |
| S5 | 0 | 3 | 45 | 25 |
| S5 | 1 | 0 | 49 | 25 |

Save all per-layout outcomes in JSONL. Report per seed and family the strict successes, physical contacts, restricted-zone endings, flight-boundary endings, timeouts, lower-boundary count and shares among validated episodes and boundary endings. Mark collapse at **≤20% strict success** and apply the established non_solving flag at 100k for **≥50% timeouts**. Compute each final gate independently. If the two seeds disagree, report both outcomes and leave the decision to the project owner. No chain or budget extension is authorized.

## Execution and recovery

Use the Task 13.13 fault budget. Every infrastructure fault is counted and journaled separately. Abort an attempt for the percentage threshold only once at least 50 episodes have been recorded and more than three faults have occurred, with the 0.5% threshold thereafter. Use the bounded same-layout startup retry before the first action. An incomplete evaluation with a simulator fault is kept in the evidence and retried from the saved checkpoint on the scheduler's next attempt. A repeat failure is marked explicitly and later replicas continue.

Run the committed source from a read-only Git snapshot and the pinned existing image. The launcher copies the existing offline runtime into that snapshot and records the commit, image and snapshot path in `results/task13-17-v2-probe/launch.json`. Results and JSONL logs are written outside the snapshot. Save complete atomic checkpoints at 5,000-decision intervals, including PPO and optimizer state, VecNormalize and the existing RNG and episode cursor state. Recovery starts new simulator episodes from the persisted cursor and is not a bit-identical replay of an interrupted in-flight rollout.

The training budget is 400,000 decisions, approximately **1 h 43 min to 2 h 01 min** at the prior 55–65 decisions/s. There are 600 planned validation episodes. Reserve **about 3 hours total** for training, validation, startup and checkpoint overhead. The launcher prints an initial UTC finish estimate.

```bash
bash scripts/run_task13_17_probe.sh --verify
bash scripts/status_task13_17_probe.sh
```

The launcher runs fully detached. After an interruption, rerun the launch script to use the same snapshot and latest saved checkpoints. The scheduler skips finished replicas. Use `bash scripts/run_task13_17_probe.sh --stop` to stop the probe container.
