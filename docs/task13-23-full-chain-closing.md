# Task 13.23 full PPO chain closing

The immutable environment v3 and observation v2 run completed **30 stages and 3,250,000 checkpointed decisions** under the approved fixed budgets. The audit committed as `d298e3b` verified completion markers, exact stage budgets, predecessor hashes, all **680 checkpoints** and **2,040 component SHA-256 hashes**. It checked the 42-value VecNormalize observations, running moments, stored reward returns, RNG state, simulator cursor and finite policy and optimizer tensors. Only fresh S1 starts had an empty optimizer at step zero. Continuation stages inherited the optimizer. The audit initially expected no optimizer at every step zero. That check was corrected before the complete audit passed. Every one of the **190 validation groups and 3,800 scored episodes** matched its fixed TUNING layout list and had a saved position trace. [Checkpoint audit and hashes](../results/task13-23-full-chain-closing/checkpoint-audit.json)

The scheduler resumed across interruptions. There were **3,251,000 logged rollout decisions**, including 1,000 repeated decisions for X1 seed 2 after resuming at 10k. Logged rollout windows totalled **9 h 48 min** and evaluation windows **3 h 38 min**. The elapsed scheduler span was **67 h 44 min**, including downtime. All 30 stages completed, with no failed-twice or blocked stage. The scoped full suite passed **268 unit and benchmark tests, two live Transport integrations and 15 Gazebo regressions**. Five sealed-layout tests and four tests whose fixture trains a CartPole checkpoint were skipped. [Test log](../results/task13-23-full-chain-closing/tests.log)

## Startup faults and recovery

The chain has **99 journal rows**, including **24 distinct same-layout startup retry declarations** and **two discarded speculative startups**. The diagnostic records for an individual retry can include Gazebo, environment and vector entries. The dump retains UTC time, chain stage, training seed, simulator journal stage, layout, reason and disposition for every row. Eight retry declarations were in training and 16 in validation. No scored episode was lost or marked as a fault.

| Chain stage | S1 | S2 | S3 | S4 | S5 | X1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Retry declarations | 3 | 0 | 3 | 3 | 13 | 2 |
| Discarded speculative startups | 0 | 0 | 0 | 0 | 2 | 0 |

At least one subscriber was missing by the readiness deadline in 12 retries, missing qualifying statistics caused nine, world discovery timed out twice, and a client pipe closed once. The two discarded preparations were S5 seed 0's S4 layout 200014 at **2026-12-23 07:40:58 UTC**, and S5 seed 1's S1 layout 200013 at **2026-12-23 10:54:22 UTC**. Both were speculative validation preparations. All complete validation groups still retained their 20 scored episodes.

The telemetry matched **37,129 complete startup intervals**, leaving 562 incomplete intervals outside the exposure analysis. All matched retry declarations began with 13–20 overlapping measured startups. Across all startup errors, there were **0/5,897** at up to ten overlapping starts, **8/6,454** at 16, and **7/2,522** at 20. S5 had 15 errors in 12,100 recorded starts, including its two discarded preparations. Eight retries occurred between 10:00 and 10:59 UTC. All error types combined had 9/4,647 starts fail in that hour, compared with 2/317 in the 06:00 hour. Time of day, stages and concurrency had unequal exposure. These counts show association with startup overlap and do not isolate host load or a time-of-day cause. [Complete worker fault dump](../results/task13-23-full-chain-closing/worker-faults.csv) · [Startup exposure and fault summary](../results/task13-23-full-chain-closing/fault-summary.json)

## TUNING short-run and retention results

Every sequence is ordered by training seeds **0–4**. Counts are strict successes out of 20 for the stage's current family. A seed solves a family at **10/20 or more**. The table uses the current family's own stage endpoint. The CSV contains all stage, checkpoint, seed and family rows, including collisions, zone and boundary types, timeouts, lower-boundary shares, collapse and non_solving flags.

| Family | 50k | Stage end | Success spread | Seeds solving | Earlier v1 chain, own stage end |
| --- | --- | --- | --- | ---: | --- |
| S1 | 17, 12, 0, 9, 7 | 20, 19, 20, 20, 16 | 80–100% | **5/5** | See matched S5 retention below |
| S2 | 1, 8, 0, 5, 0 | 0, 13, 9, 7, 8 | 0–65% | **1/5** | 5, 13, 2, 0, 7 |
| S3 | 17, 13, 11, 17, 18 | 16, 17, 18, 20, 20 | 80–100% | **5/5** | 19, 19, 20, 15, 3 |
| S4 | 16, 14, 5, 19, 13 | 17, 19, 11, 19, 15 | 55–95% | **5/5** | 13, 17, 19, 17, 17 |
| S5 | 2, 2, 2, 0, 0 | 0, 5, 4, 0, 0 | 0–25% | **0/5** | 1, 0, 1, 0, 4 at 100k |
| X1 | 8, 5, 11, 6, 10 | 8, 5, 11, 6, 10 | 25–55% | **2/5** | 6, 12, 8, 5, 14 |

S5 at 100k recorded **0, 1, 6, 0, 0**. The fixed extra 50k improved seed 1 by four successes, reduced seed 2 by two and left the other three at zero. Four seed endpoints had S5 collapse, alongside an S2 current-family collapse for seed 0. No current-family stage-end row reached the 50% timeout gate. Earlier-family collapse flags remain visible in the complete table.

| Earlier family after S5 | V3 final strict counts | Change from each seed's own stage endpoint (pp) | V3 seeds solving | V1 final strict counts |
| --- | --- | --- | ---: | --- |
| S1 | 19, 19, 16, 18, 15 | −5, 0, −20, −10, −5 | 5/5 | 16, 19, 17, 18, 16 |
| S2 | 0, 12, 14, 0, 7 | 0, −5, +25, −35, −5 | 2/5 | 2, 13, 0, 0, 7 |
| S3 | 18, 14, 7, 1, 17 | +10, −15, −55, −95, −15 | 3/5 | 7, 17, 20, 12, 17 |
| S4 | 16, 19, 11, 11, 12 | −5, 0, 0, −40, −15 | 5/5 | 8, 15, 18, 11, 14 |

At each later stage the forgetting export compares the earlier-family result with the matching seed's end-of-own-stage reference. Positive changes are retained alongside losses. It also includes S1 retention in X1. The v1 comparison uses the same 20 TUNING layout IDs where available. Observation shape, coupled start/goal altitude, training trajectory and S5 stage length differ. Those data do not isolate effects of the version changes. [Full TUNING table](../results/task13-23-full-chain-closing/tuning-per-seed-family.csv) · [Forgetting by checkpoint](../results/task13-23-full-chain-closing/forgetting-per-seed-family.csv) · [Earlier v1 results](task13-14-main-training-closing.md)

### Direct comparison with the v3 probe

| Family and seed | Probe at 50k / 100k, all 50 | Probe at 50k / 100k, matching 20 | Mixed chain at 50k / 100k, matching 20 |
| --- | --- | --- | --- |
| S2 seed 0 | 13 / 35 | 6 / 14 | 1 / 0 |
| S2 seed 1 | 3 / 38 | 1 / 15 | 8 / 13 |
| S5 seed 0 | 1 / 16 | 1 / 8 | 2 / 0 |
| S5 seed 1 | 7 / 29 | 0 / 12 | 2 / 1 |

The probe used 100% current-family sampling and fresh direct initialization. The full chain used mixed sampling and inherited the earlier-family checkpoint. The first-20 re-tabulation controls layout selection only. It does not isolate sampling, initialization, or seed effects. [V3 probe closing](task13-21-frozen-config-v3.md)

## S5 and X1 final-checkpoint diagnosis

All ten checkpoints ran deterministic inference with their frozen VecNormalize state in environment v3, on **TUNING layouts 200000–200049** for the appropriate family. This produced 500 episodes in **364.87 s**, with one recovered startup retry and no discarded case. All 200 outcomes overlapping the original chain's 20-layout validation matched by layout. No model update ran. The table gives physical and virtual threat identities and all boundary counts.

| Family | Seed | Strict / 50 | Static contacts | Mover contacts | Primary zone | Secondary zone | Boundary | Lower / 50 | Timeout |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S5 | 0 | 0 | 28 | 17 | 4 | 0 | 1 | 1 (2%) | 0 |
| S5 | 1 | 14 | 17 | 10 | 3 | 0 | 6 | 3 (6%) | 0 |
| S5 | 2 | 9 | 17 | 4 | 8 | 0 | 12 | 11 (22%) | 0 |
| S5 | 3 | 0 | 17 | 8 | 8 | 0 | 17 | 17 (34%) | 0 |
| S5 | 4 | 0 | 20 | 7 | 0 | 0 | 23 | 23 (46%) | 0 |
| X1 | 0 | 14 | 4 | 0 | 0 | 0 | 22 | 13 (26%) | 10 |
| X1 | 1 | 12 | 6 | 0 | 2 | 7 | 6 | 6 (12%) | 17 |
| X1 | 2 | 24 | 6 | 0 | 2 | 6 | 12 | 11 (22%) | 0 |
| X1 | 3 | 10 | 6 | 0 | 2 | 13 | 17 | 13 (26%) | 2 |
| X1 | 4 | 14 | 0 | 0 | 13 | 1 | 22 | 18 (36%) | 0 |

S5 ended with **99 static and 46 mover contacts** across 250 episodes. Lower-Z accounted for **55/250** episodes and **55/59** boundary events. All S5 cases terminated before the timeout category, so this checkpoint set supplies no S5 timeout dwell data. X1 lower-Z accounted for **61/250** episodes and **61/79** boundary events. Its static contacts all involved `supplementary_solid`. Its zone events split into **19 primary** and **27 secondary**.

For X1's **29 timeouts**, dwell is measured over the last ten simulated seconds at the 100 ms decision cadence. Every timeout's mean X was beyond the goal in +X. Across episodes the median offsets were **+0.983 m X, +0.641 m Y, and +0.023 m Z**. Per-episode mean goal distance ranged **0.689–2.086 m**, with median **1.264 m**. The median share of samples inside the 0.60 m near-goal band was zero. The nearest mean hazard in those windows was `zone_secondary` for 16 episodes and `restricted_zone` for 13. Those nearest-hazard identities use the existing body-proxy geometry. Position range and centroid do not identify an intentional orbit.

A downward command means applied body-Z velocity below **−0.005 m/s**. Every one of the **116 lower-boundary endings** followed both a sustained sequence of at least three downward commands and at least one downward command in the preceding second. At the terminal decision, S5 had **44 downward, 8 upward, 3 within threshold**. X1 had **53 downward, 5 upward, 3 within threshold**. A positive terminal request can coexist with a crossing after earlier downward motion. The traces show timing and direction of requests. They do not establish whether a change to action scaling, reward or controller dynamics would prevent the event.

[Per-episode diagnosis and dwell positions](../results/task13-23-full-chain-closing/diagnostic-episodes.csv) · [Final-second vertical command samples](../results/task13-23-full-chain-closing/lower-boundary-vertical-traces.csv) · [Per-seed inference summary](../results/task13-23-full-chain-closing/diagnostic-summary.json)

## Candidate follow-ups and costs

- **S5 sampling ablation.** Compare a higher current-family weight with the existing 50% reference from the same S4 predecessor artifacts, focusing on static versus mover contacts and earlier-family retention. A matched alternative for two seeds over the first 50k would cost **100k training decisions**, roughly **20–30 min** at 55–85 decisions/s, before evaluation. This tests sampling as one hypothesis for the probe-to-chain discrepancy.
- **X1 goal capture.** Segment the saved timeout traces by approach, passage and late motion to distinguish missed capture from sustained movement away from the goal. That analysis costs **zero simulator decisions**. If it motivates a reward change later, a two-seed 50k ablation costs **100k training decisions** before matched evaluation. Retain the original strict goal, collision, zone and boundary scoring.
- **Lower-boundary response.** Use the saved descent-to-crossing intervals to define a single future vertical-scale or altitude-margin reward ablation, with the same layouts and budgets. A two-seed 50k alternative costs **100k training decisions** plus evaluation. Keep the lower detector fixed and report all substituted outcomes, including contacts and timeouts.

None of these candidates was implemented or trained. The analysis leaves causal attribution, unseen-layout generalization, APF performance and real flight behavior unverified. No training, APF, confirmation or sealed test layout was used during this closure. The run's source snapshot, original saved outputs and checkpoint files were preserved.
