# Task 13.10 pre-registered S1 tuning protocol

## Data and model selection

Only S1 static layouts are used. Training samples the existing train split independently with seeds 0 and 1. The validation tuning subset is the fixed inclusive interval **200000–200049**. Seeds **200050–200099** are reserved for one later confirmation evaluation of the chosen configuration. Confirmation cannot rank candidates and the current runner has no confirmation mode. The separate checkpoint diagnostics use seeds 200000–200019 and are descriptive. The sealed test split is excluded.

Score complete replicas at the **150,000-decision** checkpoint. Report the 100,000-decision checkpoint for diagnostics. For each replica, use the fraction of completed episodes ending in physical contact, flight-boundary violation, or restricted-zone entry as the violation rate. Use strict successes divided by completed episodes as the success rate. Mean decision latency is mean wall time for deterministic prediction and one vector step as experienced by an active slot, including simulator waits and any resets within the step. Initial reset, report serialization, and checkpoint loading are outside the latency interval. Use the same eight-worker grouping for all candidates.

Rank candidates lexicographically by lower violation rate, higher strict success, then lower mean decision latency. For each metric compare the mean across the two training seeds. A difference no larger than the greater of the two candidates' seed-to-seed ranges is a tie on that metric. Report that tie before consulting the next pre-registered metric. If all metrics tie, report a shared rank and leave confirmation pending a pre-declared resolution. Never choose by eye or by the 100,000-decision report. A replica with missing required results or evaluation faults is incomplete for ranking. Preserve its outcome and fault count. Do not substitute values or drop particular layouts.

## Candidate list and compute budget

Every row is a one-factor departure from C0. All z scales, reward weights (including unchanged weights), and slew limits below are **advisor-unconfirmed**. Entropy coefficient and learning rate are PPO experiment settings.

| ID | Goal | Progress | Normalized slew limit | Action change | PPO entropy coefficient | PPO learning rate | Vertical scale | Round one |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| C0 | 5 | 1 | 0.50 | 0.05 | 0 | 0.0003 | 0.25 | Include |
| C1 | 10 | 1 | 0.50 | 0.05 | 0 | 0.0003 | 0.25 | Include |
| C2 | 5 | 2 | 0.50 | 0.05 | 0 | 0.0003 | 0.25 | Include |
| C3 | 5 | 1 | 0.25 | 0.05 | 0 | 0.0003 | 0.25 | Include |
| C4 | 5 | 1 | 0.50 | 0.10 | 0 | 0.0003 | 0.25 | Include |
| C5 | 5 | 1 | 0.50 | 0.05 | 0.005 | 0.0003 | 0.25 | Include |
| C6 | 5 | 1 | 0.50 | 0.05 | 0 | 0.0001 | 0.25 | Deferred |
| C7 | 5 | 1 | 0.50 | 0.05 | 0 | 0.0003 | 0.50 | Deferred |
| C8 | 5 | 1 | 0.50 | 0.05 | 0 | 0.0003 | 0.10 | Deferred |

Unchanged rewards are collision 5, zone 4, boundary 4, safety margin 0.15 and time 0.01. PPO uses CPU, separate 64×64 actor and critic networks, eight vector workers, 125 steps per worker per rollout, batch size 125, ten epochs, gamma 0.99, GAE 0.95, value coefficient 0.5, max gradient norm 0.5 and clip range 0.2. Observation and discounted-reward normalization are enabled during training. Validation freezes observation statistics and uses raw rewards and deterministic actions. No action filter, APF or safety layer is enabled.

Task 13.9 train phases took 45.7–50.7 minutes with inline validation. After subtracting measured inline validation windows, remaining wall time was 25.3–26.2 minutes. For scheduling, reserve **55 minutes per replica** to cover two 50-episode checkpoint replays, initialization, and slower or more reset-heavy candidates. This is a conservative planning allowance. All nine candidates would require about **16 h 30 min**. Dropping C8, C7 and C6 from the end leaves C0–C5 at **11 hours**. The reusable round-one allocation is **6 configurations × 2 seeds × 150,000 decisions = 1,800,000 training decisions** and **1,200 tuning evaluation episodes**. Keep CPU resources, layout scope and recorded compute accounting visible for future equal-effort comparisons.

## Schedule and stopping rule

Run C0 through C5 in order, seed 0 then seed 1, with one replica active at a time. Stop training each replica at exactly 150,000 decisions. Save an atomic checkpoint every 5,000 decisions and retain both evaluation snapshots. Evaluate the 100,000- and 150,000-decision snapshots after training, in their own eight-worker batch sessions. This avoids concurrent training and validation workers sharing memory and leaves the training episode stream uninterrupted between progress checkpoints.

The existing simulator fault ceiling is 0.5% of tracked training episodes. A fatal simulator, checkpoint or runner error stops the launcher and leaves the partial replica and any completed runs on disk. Resume an infrastructure interruption from the last committed checkpoint. A fault threshold or unusable required result remains a failed or incomplete record until reviewed. Finish when all twelve scheduled replicas have complete records. Do not extend training, add candidates, rerank on confirmation, or rerun a replica because of its observed score. At most one adaptive second round of up to four configurations may be proposed later. It requires a separate protocol update with reasons written before launch. This launcher does not implement it.
