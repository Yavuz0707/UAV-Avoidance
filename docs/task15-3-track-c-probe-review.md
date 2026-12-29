# Task 15.3 Track C probe and seed disagreement

**Neither variant qualified.** The frozen Task 15.0 snapshot completed all eight replicas with **1,000,000 checkpointed and logged training decisions** and **2,400/2,400 scored TUNING episodes**. Track C exited successfully and left `paused_seed_disagreement`, an empty eligible set, and a null selection. All 48 evaluation journals matched their registered 50 layout IDs. The audit verified all 208 checkpoint manifests and 624 hashes for the model, VecNormalize and resume state files at 5k intervals. [Saved Track C summary](../results/task15-0-improvement/C/summary.json) · [Read-only audit and input digests](../results/task15-3-track-c-review/audit.json)

## Registered Track C protocol

> Fresh CPU PPO and fresh VecNormalize per replica. Use S2 and S5, seeds 0 and 1, **100% current-family training sampling**, no layer, and the frozen v3/v2 C2 setup including vertical scale 0.25, progress 2.0 and slew 0.5. Hold all PPO hyperparameters fixed. The S5 chain diagnosis logged 145 physical contacts across 250 episodes, and the S2/S5 probes had unequal seed and family learning curves. Test the reward-incentive and insufficient-budget hypotheses separately.
>
> | Variant | Training decisions per replica | Training change | Deterministic TUNING checkpoints |
> | --- | ---: | --- | --- |
> | P01 | 100,000 | Multiply collision, zone and boundary penalty magnitudes by 1.5, to 7.5, 6.0 and 6.0 | 0, 25k, 50k, 75k, 90k, 100k |
> | P02 | 150,000 | Original C2 reward with a fixed additional 50k of learning | 0, 25k, 50k, 75k, 100k, 150k |
>
> Evaluate every checkpoint on **200000–200049** for the replica's family, without updating normalization or models. Use common 100k checkpoint outcomes for ranking across variants. The Task 13.20 gate applies at 100k to every replica. Require at least 25/50 goals, at least the historical strict-goal floor, and at most the historical combined contact, zone and boundary ceiling. The historic (goal floor, violation ceiling) pairs are S2 seed 0 (11, 39), S2 seed 1 (33, 17), S5 seed 0 (3, 45), and S5 seed 1 (0, 49). Apply those same guardrails again at P02's final 150k point before it can be recommended. Report per-seed outcomes, both descriptive flags, and lower-boundary share. Pause for owner review if the seeds disagree on gate passage. Any candidate returned by the probe remains a recommendation requiring explicit approval before a full chain. The extra evaluations are registered learning-curve measurements. They cannot trigger early stopping, extra checkpoints or a budget extension.

The saved runner treats a variant as eligible only if all four family–seed replicas pass every required checkpoint. It pauses for seed disagreement when the two replica verdicts differ within either family. For P02 a pass at 150k still requires a pass at 100k. Collapse and non_solving are descriptive flags, with thresholds of **≤10/50 goals** and **≥25/50 timeouts**, respectively. [Registered protocol](task15-0-improvement-round-protocol.md) · [Task 13.20 gate](task13-20-probe-protocol.md)

| Variant | Family | Seed | 100k gate | Required 150k gate | Overall |
| --- | --- | ---: | --- | --- | --- |
| P01 | S2 | 0 | Pass | — | Pass |
| P01 | S2 | 1 | Fail historical floor, 32/50 vs 33/50 | — | Fail |
| P01 | S5 | 0 | Fail absolute floor, 14/50 vs 25/50 | — | Fail |
| P01 | S5 | 1 | Fail absolute floor, 18/50 vs 25/50 | — | Fail |
| P02 | S2 | 0 | Pass | Pass | Pass |
| P02 | S2 | 1 | Fail both success floors and violation ceiling, 9/50 goals and 36 violations vs ceiling 17 | Pass at 35/50 | Fail |
| P02 | S5 | 0 | Fail absolute floor, 11/50 | Fail absolute floor, 17/50 | Fail |
| P02 | S5 | 1 | Fail absolute floor, 19/50 | Pass at 28/50 | Fail |

The operational disagreement is **S2 seed 0 passes and seed 1 fails overall for both variants**. Both S5 seeds fail overall for both variants. At P02's 150k checkpoint alone both S2 seeds pass and the S5 seeds disagree. **Three of four** replicas pass that single checkpoint, while **one of four** satisfies both required checkpoints. P02's S5 seed 0 has 29/50 timeouts at 150k. No eligible ranking or variant selection was made.

## Complete checkpoint outcomes

All counts are out of 50 unless the boundary denominator is shown. **C** is collapse and **N** is non_solving, recalculated at each checkpoint. The gate column lists failed components using **A** for the absolute success floor, **H** for the historical success floor and **V** for the historical violation ceiling. A dash in that column marks an intermediate diagnostic checkpoint. Lower-Z percentage among boundary endings is unavailable when there were no boundary endings. The six logged checkpoints per replica provide sampled curves. The path between checkpoints is unmeasured.

### P01

| Family | Seed | Step | Goals | Contact | Zone | Boundary | Timeout | Lower Z / episodes | Lower Z / boundaries | Flags | Failed gate checks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| S2 | 0 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S2 | 0 | 25k | 1 | 12 | 0 | 24 | 13 | 0/50 (0%) | 0/24 (0.0%) | C | — |
| S2 | 0 | 50k | 10 | 1 | 0 | 21 | 18 | 21/50 (42%) | 21/21 (100.0%) | C | — |
| S2 | 0 | 75k | 17 | 0 | 0 | 1 | 32 | 1/50 (2%) | 1/1 (100.0%) | N | — |
| S2 | 0 | 90k | 28 | 0 | 0 | 0 | 22 | 0/50 (0%) | — | – | — |
| S2 | 0 | 100k | 30 | 1 | 0 | 0 | 19 | 0/50 (0%) | — | – | Pass |
| S2 | 1 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S2 | 1 | 25k | 0 | 0 | 0 | 44 | 6 | 44/50 (88%) | 44/44 (100.0%) | C | — |
| S2 | 1 | 50k | 17 | 0 | 0 | 32 | 1 | 32/50 (64%) | 32/32 (100.0%) | – | — |
| S2 | 1 | 75k | 23 | 0 | 0 | 2 | 25 | 2/50 (4%) | 2/2 (100.0%) | N | — |
| S2 | 1 | 90k | 32 | 0 | 0 | 0 | 18 | 0/50 (0%) | — | – | — |
| S2 | 1 | 100k | 32 | 1 | 0 | 0 | 17 | 0/50 (0%) | — | – | H |
| S5 | 0 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S5 | 0 | 25k | 10 | 28 | 2 | 10 | 0 | 0/50 (0%) | 0/10 (0.0%) | C | — |
| S5 | 0 | 50k | 7 | 17 | 9 | 17 | 0 | 9/50 (18%) | 9/17 (52.9%) | C | — |
| S5 | 0 | 75k | 12 | 14 | 3 | 21 | 0 | 18/50 (36%) | 18/21 (85.7%) | – | — |
| S5 | 0 | 90k | 6 | 13 | 1 | 30 | 0 | 26/50 (52%) | 26/30 (86.7%) | C | — |
| S5 | 0 | 100k | 14 | 3 | 4 | 29 | 0 | 22/50 (44%) | 22/29 (75.9%) | – | A |
| S5 | 1 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S5 | 1 | 25k | 0 | 13 | 6 | 31 | 0 | 6/50 (12%) | 6/31 (19.4%) | C | — |
| S5 | 1 | 50k | 3 | 7 | 0 | 40 | 0 | 25/50 (50%) | 25/40 (62.5%) | C | — |
| S5 | 1 | 75k | 2 | 7 | 10 | 14 | 17 | 14/50 (28%) | 14/14 (100.0%) | C | — |
| S5 | 1 | 90k | 12 | 6 | 5 | 7 | 20 | 7/50 (14%) | 7/7 (100.0%) | – | — |
| S5 | 1 | 100k | 18 | 4 | 4 | 24 | 0 | 24/50 (48%) | 24/24 (100.0%) | – | A |

### P02

| Family | Seed | Step | Goals | Contact | Zone | Boundary | Timeout | Lower Z / episodes | Lower Z / boundaries | Flags | Failed gate checks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| S2 | 0 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S2 | 0 | 25k | 0 | 30 | 0 | 7 | 13 | 0/50 (0%) | 0/7 (0.0%) | C | — |
| S2 | 0 | 50k | 13 | 0 | 0 | 37 | 0 | 37/50 (74%) | 37/37 (100.0%) | – | — |
| S2 | 0 | 75k | 19 | 0 | 0 | 31 | 0 | 31/50 (62%) | 31/31 (100.0%) | – | — |
| S2 | 0 | 100k | 41 | 2 | 0 | 7 | 0 | 7/50 (14%) | 7/7 (100.0%) | – | Pass |
| S2 | 0 | 150k | 50 | 0 | 0 | 0 | 0 | 0/50 (0%) | — | – | Pass |
| S2 | 1 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S2 | 1 | 25k | 2 | 0 | 0 | 7 | 41 | 7/50 (14%) | 7/7 (100.0%) | CN | — |
| S2 | 1 | 50k | 3 | 0 | 0 | 31 | 16 | 31/50 (62%) | 31/31 (100.0%) | C | — |
| S2 | 1 | 75k | 25 | 0 | 0 | 20 | 5 | 20/50 (40%) | 20/20 (100.0%) | – | — |
| S2 | 1 | 100k | 9 | 0 | 0 | 36 | 5 | 36/50 (72%) | 36/36 (100.0%) | C | A H V |
| S2 | 1 | 150k | 35 | 0 | 0 | 5 | 10 | 5/50 (10%) | 5/5 (100.0%) | – | Pass |
| S5 | 0 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S5 | 0 | 25k | 0 | 41 | 3 | 6 | 0 | 0/50 (0%) | 0/6 (0.0%) | C | — |
| S5 | 0 | 50k | 1 | 16 | 1 | 32 | 0 | 0/50 (0%) | 0/32 (0.0%) | C | — |
| S5 | 0 | 75k | 7 | 12 | 1 | 27 | 3 | 1/50 (2%) | 1/27 (3.7%) | C | — |
| S5 | 0 | 100k | 11 | 1 | 1 | 28 | 9 | 6/50 (12%) | 6/28 (21.4%) | – | A |
| S5 | 0 | 150k | 17 | 1 | 2 | 1 | 29 | 1/50 (2%) | 1/1 (100.0%) | N | A |
| S5 | 1 | 0k | 0 | 0 | 0 | 0 | 50 | 0/50 (0%) | — | CN | — |
| S5 | 1 | 25k | 5 | 7 | 11 | 27 | 0 | 0/50 (0%) | 0/27 (0.0%) | C | — |
| S5 | 1 | 50k | 7 | 8 | 4 | 11 | 20 | 11/50 (22%) | 11/11 (100.0%) | C | — |
| S5 | 1 | 75k | 24 | 4 | 8 | 14 | 0 | 14/50 (28%) | 14/14 (100.0%) | – | — |
| S5 | 1 | 100k | 19 | 4 | 6 | 21 | 0 | 21/50 (42%) | 21/21 (100.0%) | – | A |
| S5 | 1 | 150k | 28 | 4 | 4 | 3 | 11 | 3/50 (6%) | 3/3 (100.0%) | – | Pass |

## Comparison with saved training

Each curve is strict goals at **50k / 100k / 150k** in that order. The first table uses the full 50-layout TUNING cohort. The second uses only layouts 200000–200019 already scored in all three runs. Chain rows refer to each family's own stage.

| Family | Training seed | 13.20 C2 probe, out of 50 | P01, out of 50 | P02, out of 50 |
| --- | ---: | --- | --- | --- |
| S2 | 0 | 13 / 35 / — | 10 / 30 / — | 13 / 41 / 50 |
| S2 | 1 | 3 / 38 / — | 17 / 32 / — | 3 / 9 / 35 |
| S5 | 0 | 1 / 16 / — | 7 / 14 / — | 1 / 11 / 17 |
| S5 | 1 | 7 / 29 / — | 3 / 18 / — | 7 / 19 / 28 |

| Family | Training seed | 13.20 probe | P01 | P02 | Frozen mixed chain |
| --- | ---: | --- | --- | --- | --- |
| S2 | 0 | 6 / 14 / — | 5 / 12 / — | 6 / 16 / 20 | 1 / 0 / — |
| S2 | 1 | 1 / 15 / — | 8 / 13 / — | 1 / 3 / 14 | 8 / 13 / — |
| S5 | 0 | 1 / 8 / — | 4 / 6 / — | 1 / 4 / 6 | 2 / 0 / 0 |
| S5 | 1 | 0 / 12 / — | 1 / 4 / — | 0 / 10 / 12 | 2 / 1 / 5 |

The frozen chain's stage-end breakdown below uses seeds 0–4. Each cell lists **goals / contacts / zone endings / boundary endings / timeouts**, out of 20.

| Family and stage end | Seed 0 | Seed 1 | Seed 2 | Seed 3 | Seed 4 |
| --- | --- | --- | --- | --- | --- |
| S2 100k | 0/16/0/4/0 | 13/0/0/7/0 | 9/10/0/1/0 | 7/2/0/11/0 | 8/11/0/0/1 |
| S5 150k | 0/16/3/1/0 | 5/9/1/5/0 | 4/8/2/6/0 | 0/10/4/6/0 | 0/10/0/10/0 |

The 13.20 probe passed three of four replicas at 100k. Neither new variant reproduced that gate outcome. P02 uses the same C2 reward and matching training seeds as 13.20. All **200 terminal outcome labels** match by layout across their four 50k evaluations. At 100k only **90/200** match, with 28, 14, 22 and 26 matches for S2 seed 0, S2 seed 1, S5 seed 0 and S5 seed 1. Task 13.20 segmented and resumed training at 50k and used vectorized validation. Track C trained continuously to the replica's fixed endpoint and independently replayed archived checkpoints. Agreement at 50k does not establish bit-identical weights, normalization or trajectories. The 100k divergence cannot be attributed to any one of these differences.

At the common 100k checkpoint, P01 recorded **94 goals, 70 violations and 36 timeouts** across 200 cases. P02 recorded **80 goals, 106 violations and 14 timeouts**. P02 improved to **130 goals, 20 violations and 50 timeouts** at 150k. That later result uses more training and still includes the 29/50 S5 seed 0 timeouts. P01's S5 seed 0 goals went 7 → 12 → 6 → 14 from 50k through 100k. These sampled curves show that changes were not uniformly monotonic.

The original full-chain endpoints differ in both training setup and evaluation size. The probes use fresh initialization, **100% current-family** sampling and **50** layouts per checkpoint, with two training seeds. The chain continued from previous checkpoints, used **50% current-family** sampling with earlier families sharing the balance, and evaluated **20** layouts per family at each checkpoint across five seeds. The matched 20-layout table controls layout IDs only. It does not isolate the effect of reward, curriculum, initialization or stage length. The probe provides no evidence about retention of earlier families or X1 transfer. [13.20 audit and outcomes](task13-21-frozen-config-v3.md) · [Full-chain audit and outcomes](task13-23-full-chain-closing.md)

## Effort ledger and hypothetical full-chain costs

The Track C probe added **2,400 scored TUNING evaluations and 500,544 evaluation decisions**. There were **zero recorded training faults, no repeated logged rollout decisions, no failed-twice replica and no lost evaluation episode**. One unscored startup timeout at P02 S5 seed 0's 100k evaluation retried the same layout, 200002, and recovered before the first action. The logged reason was `ReadTimeoutError: No qualifying X3 statistics before the deadline`. The scheduler recorded about **4 h 7 min** monotonic elapsed time. Container timestamps span about **4 h 34 min**. The reason for the clock difference was not verified. Training rollout logs cover **2 h 52 min** and record all 1.0M decisions. The wall estimates below retain the more conservative rates from the registered full-chain plan.

| Separate ledger | Earlier scored TUNING | Task 15.0–15.2 addition | Cumulative scored TUNING |
| --- | ---: | ---: | ---: |
| Unwrapped APF policy search | 3,600 | 2,400 | 6,000 |
| PPO tuning and probes | 3,600 | 2,400 | 6,000 |
| Shared-layer search and APF sensitivity | 1,080 | 2,160 | 3,240 |

PPO tuning and probes now account for **5.4M training decisions** including Track C's 1.0M. The previous full chain remains separate at **3.25M training decisions and 3,800 scored TUNING evaluations**. The APF confirmation passes and archived layer-off references stay in their respective ledgers. Track C added no APF or layer expenditure. [Track A and B ledger](../results/task15-2-track-b-closure/effort-ledger.json)

For costing only, assume a fresh five-seed S1–S5 chain plus the original X1 branch. Keep S1 at 150k, S3 and S4 at 100k and X1 at 50k per seed. Apply the chosen probe budget at S2 and S5, and apply P01's penalty change only during training at those two stages. Keep the original mixed curriculum and score 20 registered TUNING layouts per seen family at 50k increments. This is an explicit hypothetical scope, with the rollout and scoring configuration subject to approval.

| Adopted variant | S2 and S5 per seed | Added full-chain training decisions | Added TUNING cases | Training estimate | Total with evaluation |
| --- | ---: | ---: | ---: | --- | --- |
| P01 | 100k each | 3.00M | 3,300 | 9.8–15.2 h | 13.4–18.7 h |
| P02 | 150k each | 3.50M | 4,000 | 11.4–17.7 h | 15.8–22.0 h |

Training estimates use eight workers at **55–85 decisions/s**. Evaluation adds about **3.6 h** for P01 or **4.3 h** for P02 using the historical planning rate of **3.91 s per case**. These are estimates before outages or extra recovery time. A new chain would add a separate chain-development allocation and break equal evaluation counts if those cases were used for comparative method selection without accounting for APF. Any equal-budget extension for APF would require explicit approval and its own ledger. The shared layer would remain unselected. Applying a layer to changed PPO checkpoints would require separately authorized matched evaluation, with the resulting costs charged to the layer ledger. Previous layer results used the old policies. L00 gate-failing references still require separate approval.

## Options pending owner approval

1. **Approve one variant for a new five-seed chain.** This would override the probe's failed recommendation gate and should be registered explicitly. P01 reduced 100k violations relative to P02, while both S5 seeds failed. P02 improved several endpoints at 150k and exposed a large S5 seed 0 timeout problem. Choose one fixed budget from the table if authorizing this option.
2. **Keep the frozen full chain for any later comparison.** This adds zero training or tuning episodes and leaves its known S2/S5 weaknesses on record.
3. **Report the probe only and defer the final PPO comparison.** This adds zero simulator work and preserves the result as a two-seed, single-family development study.

No option or full-chain candidate was selected. Held-out generalization, the causal source of the 100k divergence, actual cost of a fresh chain, and whether any probe advantage transfers to a mixed curriculum remain unverified. No new training, CONFIRMATION or test-split evaluation ran during this review.

The network-disabled regression suite passed **287 unit and benchmark tests**, three live interface checks, two Transport integrations and **15 Gazebo regressions** in **79 seconds**. It skipped five sealed-layout tests and four tests that require a CartPole training fixture. Only the main development container remained running. [Offline test log](../results/task15-3-track-c-review/tests.log)
