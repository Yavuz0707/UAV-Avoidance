# Task 13.14 main training closing

The canonical main-training result accounts for all **25 completed stages** and **2,250,000 additional decisions**. It uses the 24 successful original stages and the isolated seed 1 S5 rerun. The manifest maps each stage to its evidence and final model and normalization digests. The failed original S5 attempt remains in the historical audit. Its midpoint is superseded by the rerun midpoint in the canonical table. [Canonical stage manifest](../results/task13-14-closing/completed-stages.json) · [Original training audit](task13-13-main-training-audit.md)

## S5 seed 1 verification and fault rule

The rerun's completion marker matched S5 seed 1, its 50% current and 12.5% each earlier-family weights, and the original S4 predecessor digest. Its stage-start manifest matched the original attempt and its training summary recorded **100,000 decisions**. The audit loaded all **21 checkpoints**, at 5,000-decision intervals, and verified their **63 component hashes**, matching stage, seed and timestep, optimizer state, and finite VecNormalize observation and return statistics. The final PPO SHA-256 is **0f8dc53972d6eb9a93dfe7168d4e4022f1768514d410566f28cfee54d1570**. The rerun logged zero final training faults and one infrastructure fault during evaluation. No scored evaluation was lost. [Rerun checkpoint audit](../results/task13-14-closing/s5-seed-1-audit.json)

Every seed's S2–S4 and X1 stages, and S5 seeds 0, 2, 3 and 4, used the original 0.5% limit from episode 50 with no absolute allowance. **Only the canonical S5 seed 1 rerun** used the new three-fault allowance. Its superseded first attempt used the original guard.

## TUNING table and flags

The final table has **150 rows and 3,000 scored episodes**, with zero scored faults and 13 infrastructure faults across the evaluation rows. It includes strict success counts and percentages, collision, zone, boundary, lower, upper and lateral boundary counts, timeout counts, both flags, source and model digest, and missing-value markers. Each row uses its family's same 20 TUNING layouts, 200000–200019. [Complete checkpoint table](../results/task13-14-closing/tuning-per-seed-family.csv)

The existing **non_solving** flag applies only to the current family at stage end, when at least 50% of valid episodes time out. **Collapse** applies to each scored family at stage end when strict success is **20% or lower**, including earlier families. The separate checkpoint indicator surfaces the same threshold at 50k. X1's 50k checkpoint is its stage end. Blank flag values indicate the rule does not apply at that checkpoint or family.

- **S5 seed 1** ended at 0/20 strict success, with 12 collisions, six zone violations, two lower-boundary endings, and zero timeouts. Collapse is true and non_solving is false.
- **S2 seed 3** recorded 0/20 strict success at 50k, with 17 collisions, three boundary violations, and zero timeouts. At 100k it again recorded 0/20, with 11 collisions, eight boundary violations, and one timeout. The midpoint is marked low-success and the endpoint is flagged as collapse.
- **S3 seed 4** recorded 3/20 strict successes and 17 timeouts at stage end. Both flags are true. It is the only end-stage non_solving flag in the canonical table.
- All five S5 seeds met the collapse criterion on S5. Across all stage-end family rows, eight current-family rows and eight earlier-family rows were flagged.

## Per-family results

For this summary, a seed solves a family if it scores **at least 10 strict successes out of 20**. This reporting threshold is separate from the two flags. For S2–S5, the first table uses each family's own stage-end checkpoint. X1 uses the end of its independent branch. S1 uses the final chain checkpoint to measure retention.

| Family | Seed 0 | Seed 1 | Seed 2 | Seed 3 | Seed 4 | Success spread | Seeds solving |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| S1 at final S5 | 16 | 19 | 17 | 18 | 16 | 80–95% | 5/5 |
| S2 at end S2 | 5 | 13 | 2 | 0 | 7 | 0–65% | 1/5 |
| S3 at end S3 | 19 | 19 | 20 | 15 | 3 | 15–100% | 4/5 |
| S4 at end S4 | 13 | 17 | 19 | 17 | 17 | 65–95% | 5/5 |
| S5 at end S5 | 1 | 0 | 1 | 0 | 4 | 0–20% | 0/5 |
| X1 at end X1 | 6 | 12 | 8 | 5 | 14 | 25–70% | 2/5 |

### Retention after S5

The table shows strict successes out of 20 and change in percentage points from the original reference. For S1, the reference is the seed's frozen C2 checkpoint scored on these same 20 tuning layouts. For S2 through S4 it is the 100k checkpoint of that family's own stage. Signed changes for all later checkpoints, including intermediate stages and X1's S1 evaluation, are in the forgetting file. [Complete forgetting table](../results/task13-14-closing/forgetting-per-seed-family.csv)

| Family | Seed 0 | Seed 1 | Seed 2 | Seed 3 | Seed 4 | Seeds solving |
| --- | --- | --- | --- | --- | --- | ---: |
| S1 | 16 (−20 pp) | 19 (0 pp) | 17 (−15 pp) | 18 (+25 pp) | 16 (−5 pp) | 5/5 |
| S2 | 2 (−15 pp) | 13 (0 pp) | 0 (−10 pp) | 0 (0 pp) | 7 (0 pp) | 1/5 |
| S3 | 7 (−60 pp) | 17 (−10 pp) | 20 (0 pp) | 12 (−15 pp) | 17 (+70 pp) | 4/5 |
| S4 | 8 (−25 pp) | 15 (−10 pp) | 18 (−5 pp) | 11 (−30 pp) | 14 (−15 pp) | 4/5 |

## Verification scope

Full discovery found 157 core tests and 106 benchmark tests. **254 passed**. Five legacy checks using sealed material and four fixtures that train PPO were excluded. Both read-only integrations and all 15 Gazebo checks passed. The closing evaluation uses TUNING evidence only. Performance on unseen layouts, confirmation, and the sealed test set remains unverified here. Seed 1 is the only S5 replica under the changed fault allowance. A causal effect of that allowance on policy performance, and the original interrupted run's final S5 result, are unverified. [Test log](../results/task13-14-closing/tests.log)
