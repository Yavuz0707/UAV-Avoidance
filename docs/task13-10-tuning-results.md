# Task 13.10 S1 tuning results

## Planned and executed budget

The registered plan and the scheduler agree. C0, C1, C2, C3, C4 and C5 each ran training seeds 0 and 1, for **12 completed replicas**. C6 (learning rate 0.0001), C7 (vertical scale 0.50) and C8 (vertical scale 0.10) were removed from the end before launch. The protocol allows 55 minutes per replica. All nine candidates at two seeds would take **16 h 30 min**, above the 12-hour cap. The reduced estimate was **11 h**. The sweep used eight CPU workers per replica. [Plan and rules](task13-10-tuning-protocol.md)

For later equal-effort APF accounting, the executed allocation was **6 configurations × 2 seeds × 150,000 decisions = 1,800,000 completed training decisions**, plus **1,200 scored tuning episodes**. Scheduler timestamps show **6 h 12 min 04 s** for completed attempts and **56 s** for the two failed attempts, or **6 h 13 min 00 s active**, including checkpoint validation. Calendar elapsed time was **24 h 05 min 41 s**, including the intervals while the detached launcher was stopped. The failed attempts add some uncommitted training decisions, so 1,800,000 is the completed budget. The first failed C1 attempt logged 2,000 decisions with no surviving exact stop counter. The first failed C2 attempt recorded 1,960. Report the active and completed budgets separately. All vertical scales, reward weights and slew choices are **advisor-unconfirmed**.

## Artifacts and retries

All 12 replicas had a matching completion marker, 150,000 training decisions, and 31 checkpoint directories from zero through 150,000 in increments of 5,000, including archived checkpoints. The audit verified **372 checkpoint sets and 1,116 SHA-256 hashes**. Each PPO archive loaded on CPU and matched its recorded timestep and training seed. Nonzero snapshots had optimizer state. All VecNormalize objects enabled observation and return normalization and had 36 observation dimensions and finite means and variances. Resume metadata matched the checkpoint and training target. All completed training attempts recorded zero faults and restarts. C1 seed 0 and C2 seed 1 each failed once and then resumed from the step-zero checkpoint. No other replica had multiple registered attempts. [Checkpoint audit](../results/task13-10-closing/checkpoint-audit.json)

## Why startup timeout 200031 did not affect the scored fault count

C5 seed 1 logged a Gazebo startup timeout at **2026-12-09 11:57:27.590303 UTC** during the 100k replay. The server had loaded the world, but the native client raised **ReadTimeoutError: No qualifying X3 statistics before the deadline**. Seed 200031 nevertheless has a scored **goal** outcome in that replay after 148 decisions, with no fault reason. It also has a goal at 150k. The 100k row contains 50 valid episodes and zero scored faults. [Startup record](../results/task13-10-closing/startup-200031.jsonl)

The evaluator counts a scored fault only when a selected slot's first completed trial has no valid episode outcome. A startup timeout can therefore be an infrastructure incident without becoming an episode fault. This journal contains only the Gazebo startup stage, with no environment reset or prefetch failure and no vector recovery for the event. A consumed failing spare would produce an environment prefetch record before the fresh fallback. The surviving evidence supports an unused speculative start that was discarded. There is no recorded retry or fallback for that specific startup, and the exact discard site was not logged. Other replicas did log infrastructure recoveries during evaluation. Those records remain relevant to runtime reliability, distinct from the zero scored episode faults. [Evaluator](../tests/task13-9-ppo-smoke.py) · [Prepared-server cleanup](../src/uav_avoidance/environment_prefetch.py)

## Tuning results

Each seed cell shows **violation rate / strict success rate / timeout count / lower-boundary count / mean decision latency in ms**. Each cell represents 50 episodes on validation seeds 200000–200049. Violations count contact, flight boundary and restricted-zone endings. Timeout and lower-boundary columns are counts. [Replica metrics CSV](../results/task13-10-closing/replica-metrics.csv)

### 100,000 decisions

| Config | Seed 0 | Seed 1 |
| --- | --- | --- |
| C0 | 8% / 42% / 25 / 3 / 58.93 | 2% / 6% / 46 / 0 / 58.11 |
| C1 | 2% / 44% / 27 / 0 / 59.21 | 2% / 6% / 46 / 0 / 56.27 |
| C2 | 6% / 90% / 2 / 2 / 60.85 | 2% / 94% / 2 / 0 / 63.19 |
| C3 | 12% / 88% / 0 / 6 / 60.70 | 52% / 38% / 5 / 25 / 62.67 |
| C4 | 100% / 0% / 0 / 0 / 61.52 | 100% / 0% / 0 / 0 / 70.68 |
| C5 | 4% / 0% / 48 / 0 / 57.63 | 14% / 64% / 11 / 4 / 65.45 |

### 150,000 decisions

| Config | Seed 0 | Seed 1 |
| --- | --- | --- |
| C0 | 30% / 70% / 0 / 13 / 62.60 | 2% / 2% / 48 / 0 / 55.40 |
| C1 | 2% / 78% / 10 / 0 / 63.00 | 2% / 2% / 48 / 0 / 55.86 |
| C2 | 14% / 86% / 0 / 6 / 72.23 | 6% / 90% / 2 / 2 / 62.43 |
| C3 | 2% / 92% / 3 / 0 / 64.23 | 8% / 92% / 0 / 0 / 62.38 |
| C4 | 100% / 0% / 0 / 0 / 62.35 | 100% / 0% / 0 / 0 / 69.42 |
| C5 | 2% / 0% / 49 / 0 / 58.68 | 2% / 78% / 10 / 0 / 64.41 |

## Registered ranking and confirmation

Rank uses the 150k checkpoint only. For each pair, compare mean violations first, mean strict success second, and mean decision latency third. At each criterion a difference no greater than the larger of the two within-configuration seed ranges is a tie on that criterion. The 100k checkpoint is descriptive. [Pre-registered rule](task13-10-tuning-protocol.md)

| Config | Violation mean / seed range | Strict success mean / seed range | Latency mean / seed range |
| --- | ---: | ---: | ---: |
| C0 | 16% / 28 pp | 36% / 68 pp | 59.00 / 7.19 ms |
| C1 | 2% / 0 pp | 40% / 76 pp | 59.43 / 7.14 ms |
| C2 | 10% / 8 pp | 88% / 4 pp | 67.33 / 9.80 ms |
| C3 | 5% / 6 pp | 92% / 0 pp | 63.30 / 1.85 ms |
| C4 | 100% / 0 pp | 0% / 0 pp | 65.88 / 7.07 ms |
| C5 | 2% / 0 pp | 39% / 78 pp | 61.55 / 5.73 ms |

**Shared rank 1: C0, C1, C2, C3, C5. Rank 6: C4.** All ten pairs in the top group tie across all three criteria. C4 loses to each on violations. C4 is the only configuration distinguishable from C0 under this rule, and it performed worse. For example, C3's 11 percentage-point violation improvement and 56-point strict success improvement relative to C0 lie within the respective maximum seed ranges of 28 and 68 points. Its roughly 4.30 ms latency difference also lies within the larger seed range. These are protocol ties on two training seeds, with no statistical equivalence claim.

For a descriptive threshold of at least 90% timeouts at 150k, **three of six configurations** had a timeout collapse on one seed: C0 seed 1 (48/50), C1 seed 1 (48/50), and C5 seed 0 (49/50). Their other seeds timed out in 0, 10, and 10 episodes, respectively. C4 had zero strict successes on both seeds with every episode ending in a violation. Two seeds are enough to expose sensitivity here and give a limited view of its frequency.

The registered protocol ends in a shared rank when all three criteria tie. No configuration was selected and confirmation seeds 200050–200099 were left unopened. **Proposed tie-break, pending approval:** among the tied configurations, lexicographically minimize the worse seed's violation rate, maximize the worse seed's strict success, then minimize the worse seed's latency. Keep a shared rank if those also tie. This reuses tuning data, keeps violation priority, and would favor C1 over C5 at the second criterion after both have a worst-seed violation rate of 2%. C1's worse-seed strict success was also only 2%, which is a limitation of the violation-first rule when timeouts dominate. The proposal was formulated after the sweep. It has not been applied.

## Round-two proposal pending approval

Use C0 as a concurrent control and revisit the three deferred one-factor candidates. Keep 150,000 decisions, the same eight-worker CPU setup and matched training seeds **2, 3 and 4** across all four configurations. This would bring C0 to five training seeds overall. Compare the round-two arms on their three matched seeds and preserve outcomes and spread separately. Avoid using a single favorable seed or choosing a checkpoint by eye.

| Candidate | Change from C0 | Reason to test |
| --- | --- | --- |
| C0 | No change | Quantify fresh-seed variance and provide a matched comparison. |
| C6 | PPO learning rate 0.0001 | Test whether smaller updates reduce seed sensitivity. This is a hypothesis. |
| C7 | Vertical scale 0.50 | Test whether greater vertical authority helps recovery. Stronger downward actions could also increase lower-boundary violations. |
| C8 | Vertical scale 0.10 | Test whether attenuating descent reduces lower-boundary violations. It could also make ascent slower and change timeouts. |

At 150k, lower-boundary endings accounted for 13 of 15 violations for C0 seed 0 and 6 of 7 for C2 seed 0. That motivates C7 and C8 without implying their effect. The proposed round is **12 replicas, 1.8 million decisions, 1,200 tuning episodes**, with **11 hours** reserved by the registered planning rate and about **6 h 12 min** at the observed successful-attempt pace. This proposal has not been launched. It requires approval and a protocol update before any run.

## Regression and Git verification

The fault-journal fix was committed locally as 55c9b7c. Full test discovery found 157 core tests and 100 benchmark tests. Five pre-existing core cases that explicitly access sealed layouts or a sealed manifest digest were skipped to keep the sealed material closed. The other **252 tests passed**, including the four bounded CartPole fixtures and both new fault-journal tests. Both read-only integrations and all **15 Gazebo checks** passed. The Task 13.9 and Task 13.10 diagnostics checksums also passed. [Test log](../results/task13-10-closing/tests.log)
