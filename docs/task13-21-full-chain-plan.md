# Task 13.21 proposed full-chain training plan

Proposal dated **2026-12-22 UTC**. Awaiting owner approval. No launcher or training execution is in scope for this task. Use [the frozen v3 configuration](task13-21-frozen-config-v3.md).

## Budget and sampling

Start **five independent training seeds 0–4** with fresh PPO and fresh 42-value VecNormalize at S1. The old observation-v1 checkpoints cannot initialize the new input shape. Carry each seed's own model, optimizer, normalizer and RNG through its curriculum. Use eight workers and run the seeds sequentially.

| Stage | Decisions per seed | Training mix | Checkpoints evaluated within stage |
| --- | ---: | --- | --- |
| S1 static | 150k | 100% S1 | 50k, 100k, 150k |
| S2 passage | 100k | 50% S2 and 50% S1 | 50k, 100k |
| S3 encounter | 100k | 50% S3 and 25% each S1 and S2 | 50k, 100k |
| S4 side crossing | 100k | 50% S4 and 1/6 each S1–S3 | 50k, 100k |
| S5 multiple threats | 150k | 50% S5 and 12.5% each S1–S4 | 50k, 100k, 150k |
| X1 separate branch | 50k | 50% X1 and 50% S1 | 50k stage end |

Use the existing deterministic, seeded family-weight sampler. Keep 100k for S2 because both v3 probe seeds passed the gate at that budget. Keep 100k as the baseline for S3 and S4, where the probe provides no learned-policy curve. The S5 seeds gained 15 and 22 strict successes from 50k to 100k, while seed 0 remained below the common floor. Propose one fixed extra 50k at S5 to measure whether the disparity persists. Keep its 100k readout for comparison and report the 150k readout even if performance declines. The single-family probe curves do not establish that these budgets will transfer to mixed training. No stage receives an adaptive extension.

Launch X1 only after the main chain. Each X1 seed branches from its own **S1 150k checkpoint** with matching VecNormalize and optimizer. X1 remains independent of S2–S5. Train with no safety layer or action filter.

## Evaluation and reporting

Use the fixed **20 TUNING seeds 200000–200019 per family**, evaluated deterministically with matched frozen normalizers. At each scheduled stage checkpoint evaluate every family seen so far. For X1, evaluate X1 and S1. Record exact seed list, checkpoint hash, strict success, contact, zone and boundary types, timeout and lower-boundary share, and infrastructure faults separately. Persist each seed's full spread and earlier-family retention. Collect timestamped position and goal-distance traces during this already planned evaluation if available, so later timeout dwell can be located from saved data.

At stage end record **collapse** for any measured family with strict success ≤20%. Record **non_solving** for the current family with timeout rate ≥50%. Show both independently. The flags are descriptive and do not steer continuation. Preserve failed evaluations and report them as unavailable or incomplete without reducing the denominator silently. The 50-layout Task 13.20 gate remains a probe result. This plan uses 20-layout monitoring and neither transfers those historical count thresholds nor uses them for selection. Confirmation and test layouts are outside the plan.

The proposed schedule has **3,800 scored TUNING episodes**, including 200 in the X1 branch. Expected training is **3.00M decisions** for S1–S5 plus **250k** for X1. At **55–85 decisions/s across eight workers**, the 3.25M total takes about **10 h 37 min–16 h 25 min of training**. Applying the Task 13.20 checkpoint evaluation rate, about **3.91 s per scored episode** from the eight 50k/100k batches, adds about **4 h 08 min**. The resulting **14 h 45 min–20 h 33 min** excludes unexpected outages, additional checkpoint I/O and retries. Reserve **16–22 hours** as an initial planning window. Actual v3 mixed-chain throughput remains unverified.

## Proposed detached execution design

Before any approved launch, commit the final plan, launcher and status script. Build a read-only snapshot from the exact Git commit, pinned CPU image ID and copied offline package and ledger runtime. Verify source, runtime and plan digests and store them with the snapshot path. Run a network-disabled detached container with its own writable evidence directory. A single launcher lock prevents concurrent copies. Never read the live checkout while training.

Save atomic checkpoints every **5,000 decisions**, including verified model and optimizer, VecNormalize, stage ID, family-sampling RNG, simulator seed cursor and attempt state. Keep evaluated checkpoints and their logs. A resume from the latest verified checkpoint starts new simulator episodes at the saved cursor, so a crash recovery is not a bit-identical in-flight replay. Skip verified complete stages and completed evaluation groups. Account for replayed decisions separately. Retry a failed stage once under the frozen fault policy. Preserve failed-twice and blocked downstream records, then continue other seeds. Status should show active seed and stage, checkpoint, evaluation, faults and retries, completed or blocked stages, log paths and estimated finish. After an approved launch, verify detachment once and stop polling.

## Equal-effort APF ledger

| Historical work | Completed replicas | Completed PPO decisions | Scored TUNING or validation episodes |
| --- | ---: | ---: | ---: |
| Task 13.10 rounds 1+2, seven configurations and five distinct seeds | 24 | 3,600,000 | 2,400 |
| Task 13.17, observation v2 and environment v2 | 4 | 400,000 | 600, including 200 untrained-reference episodes |
| Task 13.20, observation v2 and environment v3 | 4 | 400,000 | 600, including 200 untrained-reference episodes |
| Formal tuning and v2/v3 probe subtotal | **32** | **4,400,000** | **3,600**, including 400 untrained-reference episodes |
| Task 13.9 exploratory smoke, two arms with one training seed | 2 | 300,000 | 320 saved PPO validation episodes |
| Total including the completed exploratory smoke | **34** | **4,700,000** | **3,920** PPO/associated validation episodes |

The Task 13.10 recorded attempt wall time was about **14 h 15 min**, with incomplete timing for three interrupted attempts. Tasks 13.17 and 13.20 recorded about **1 h 08 min** and **1 h 06 min** in training rollouts and about **39 min** each in validation windows. Task 13.20's scheduler spanned **2 h 05 min**. Keep measured active phases and scheduler elapsed time separate. The Task 13.9 abandoned earlier attempt, standalone diagnostic control episodes, confirmation evaluations, educational CartPole and completed main training are outside the formal tuning subtotal. The proposed chain is a future budget entry, and has consumed no decisions. [Round 2 budget audit](task13-10-tuning-results-round2.md) · [Exploratory smoke](task13-9-prefetch-and-smoke.md)

A later APF protocol should permit equivalent tuning compute and scored layout exposure. Track candidate configurations, seed reuse, simulator decisions, evaluation episodes, worker-hours and failures for both methods. Distinguish auxiliary smoke and untrained reference costs from scored tuning, and state the accounting rule before APF tuning starts. The training decision count is an effort measure and is not an automatic substitute for APF tuning trials.

Give APF the identical environment v3 layout, mover clock, 0.55 m start and goal, warmup, action envelope and detector rules, plus the same 42-value observation information at the same decision timestamps. Supply the masked nearest-surface records, relative velocities, CPA fields, zone flags and S2 opening features in raw SI units. A fixed training-derived normalization on PPO inputs does not add scene information. Keep oracle waypoints, hidden object geometry, and simulator-only detector data outside both decision inputs. Use matched scoring and layout lists. This document authorizes no APF implementation, tuning or evaluation.
