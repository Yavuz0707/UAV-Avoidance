# Task 15.5 P02 chain closure

**The frozen chain remains the main PPO.** P02 improved the combined S2/S5 solve count, but did not retain the required number of solving seeds on S3. The audit applied the registered rule to the 25 main-family own-stage endpoints and reproduced the designation saved by the scheduler. A separately authorized sealed test will use only the frozen chain. This closure opened no CONFIRMATION or test layouts. [Registered protocol](task15-4-p02-chain-protocol.md) · [Saved designation and integrity verification](task15-5-evidence/verification.json)

## Mechanical application of the registered rule

A solve is **≥10/20 strict goals at the end of that family's own stage**. Both conditions are required.

| Registered condition | Frozen chain | P02 chain | Result |
| --- | --- | --- | --- |
| (a) S2 plus S5 solving seeds must increase | 1 + 0 = 1 | 2 + 0 = 2 | Pass |
| (b) S1, S3 and S4 must each retain their solve count | 5, 5, 5 | 5, 4, 5 | Fail on S3 |

P02 S3 seed 1 reached **0/20 goals and 20/20 lower-Z boundary endings** at its own stage end. The frozen S3 seed 1 reached **17/20 goals** on those same layouts. P02's seed 1 later reached 15/20 on S3 at the S5 checkpoint. That retention result has a different checkpoint identity and does not enter the registered rule. X1 is supplemental.

## Integrity and regression checks

All **30/30 parts** completed at their original budgets, with no failed-twice or blocked marker. The audit verified **730 atomic checkpoints** across steps 0 through each stage end, **2,190 component hashes**, previous-stage model provenance, and fresh S1 versus continuation optimizer state. It loaded the checkpoint policies on CPU, checked finite policy and optimizer tensors, and checked the 42-value VecNormalize means, variances and counts, including finite nonnegative variances. It also verified the saved RNG and layout cursors, exact 20-layout lists, trace identities and lengths, and model-hash links from evaluations. All **160 groups and 3,200 scored episodes** were complete.

The network-disabled suite passed **287 unit and benchmark tests**, three live interface checks, two Transport integrations and **15 Gazebo regressions** in **88 seconds**. Five sealed-layout checks and four tests with a CartPole training fixture were skipped. Verification is recorded in `9366b01`. [Per-part final hashes and verification counts](task15-5-evidence/verification.json) · [Local audit and test logs](../results/task15-5-p02-chain-closing/)

## Worker faults

The fault dump contains **107 raw records** across component journals. These describe **25 same-layout startup retries** and **four discarded speculative starts**, with additional entries for the same incident at different runtime layers.

| Chain stage | S1 | S2 | S3 | S4 | S5 | X1 | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Recovered startup retries | 1 | 2 | 2 | 8 | 8 | 4 | 25 |
| Discarded speculative starts | 1 | 0 | 2 | 0 | 1 | 0 | 4 |

Of the recovered startups, **eight were in training and 17 in validation**. The recorded reasons were 14 missing qualifying X3 statistics, eight missing twist subscribers and three world-discovery timeouts. The four discarded starts were failed speculative preparations in validation. Their journal rows are marked unscored. All 17 validation retries reconcile with the infrastructure-fault counters. No scored episode was missing, invalidated, or counted as a simulator fault. The audit verifies scoring completeness and recovery records. It did not replay matched trajectories to test whether retries altered them. [Complete fault CSV with timestamps, layouts, reasons and dispositions](task15-5-evidence/worker-faults.csv) · [Local raw JSONL dump](../results/task15-5-p02-chain-closing/worker-faults-raw.jsonl)

## P02 and frozen chain TUNING comparison

Each goal sequence is ordered by training seeds **0–4**, out of **20** per seed. X1's 50k and stage end coincide. The CSV includes every scheduled family at every checkpoint, individual contact/zone/boundary counts, lower-, upper- and lateral-boundary endings, lower-boundary share, timeouts, collapse and non_solving flags, and forgetting relative to each seed's own-stage result. Frozen-chain numbers are matched by seed, stage, family and checkpoint role.

| Family | Frozen 50k | P02 50k | Frozen stage end | P02 stage end | Frozen / P02 seeds solving | P02 spread |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | 17, 12, 0, 9, 7 | 17, 12, 0, 9, 7 | 20, 19, 20, 20, 16 | 15, 19, 20, 19, 20 | 5/5 · 5/5 | 15–20/20 (75–100%) |
| S2 | 1, 8, 0, 5, 0 | 6, 1, 6, 7, 6 | 0, 13, 9, 7, 8 | 6, 4, 12, 6, 15 | 1/5 · 2/5 | 4–15/20 (20–75%) |
| S3 | 17, 13, 11, 17, 18 | 15, 0, 20, 20, 16 | 16, 17, 18, 20, 20 | 17, 0, 20, 18, 20 | 5/5 · 4/5 | 0–20/20 (0–100%) |
| S4 | 16, 14, 5, 19, 13 | 14, 10, 18, 17, 10 | 17, 19, 11, 19, 15 | 15, 15, 17, 18, 12 | 5/5 · 5/5 | 12–18/20 (60–90%) |
| S5 | 2, 2, 2, 0, 0 | 2, 0, 0, 0, 5 | 0, 5, 4, 0, 0 | 3, 0, 6, 0, 0 | 0/5 · 0/5 | 0–6/20 (0–30%) |
| X1 | — | — | 8, 5, 11, 6, 10 | 13, 6, 12, 9, 8 | 2/5 · 2/5 | 6–13/20 (30–65%) |

The P02 current-family stage-end collapse flags were S2 seed 1, S3 seed 1 and S5 seeds 0, 1, 3 and 4. No P02 own-stage endpoint triggered non_solving. Full flags and outcome counts are retained side by side. [All 160 per-seed, per-family checkpoint rows](task15-5-evidence/tuning-comparison.csv)

### Earlier-family retention

Each cell again lists seeds 0–4. The change is in percentage points relative to the matching seed's own-stage P02 baseline, including gains as well as forgetting. The complete CSV also records the 50k earlier-family observations and relative changes for both chains.

| Stage end | Earlier family | Frozen goals /20 by seed | P02 goals /20 by seed | P02 Δ vs its own-stage baseline (pp) |
| --- | --- | --- | --- | --- |
| S2 | S1 | 18, 17, 19, 18, 19 | 20, 10, 16, 17, 20 | +25, -45, -20, -10, +0 |
| S3 | S1 | 20, 14, 16, 20, 20 | 15, 11, 16, 19, 18 | +0, -40, -20, +0, -10 |
| S3 | S2 | 0, 0, 5, 0, 9 | 7, 5, 16, 7, 11 | +5, +5, +20, +5, -20 |
| S4 | S1 | 20, 18, 15, 20, 17 | 19, 12, 15, 20, 20 | +20, -35, -25, +5, +0 |
| S4 | S2 | 2, 3, 5, 0, 9 | 7, 13, 3, 6, 14 | +5, +45, -45, +0, -5 |
| S4 | S3 | 20, 16, 15, 20, 20 | 19, 5, 20, 16, 20 | +10, +25, +0, -10, +0 |
| S5 | S1 | 19, 19, 16, 18, 15 | 16, 18, 15, 19, 17 | +5, -5, -25, +0, -15 |
| S5 | S2 | 0, 12, 14, 0, 7 | 7, 13, 13, 0, 8 | +5, +45, +5, -30, -35 |
| S5 | S3 | 18, 14, 7, 1, 17 | 19, 15, 19, 17, 19 | +10, +75, -5, -5, -5 |
| S5 | S4 | 16, 19, 11, 11, 12 | 16, 18, 19, 13, 8 | +5, +15, +10, -25, -20 |
| X1 | S1 | 20, 18, 20, 20, 16 | 20, 17, 20, 16, 17 | +25, -10, +0, -15, -15 |

Both chains use the same v3 environment, v2 observations, frozen C2 reward, five seeds, mixed family weights and 20 TUNING layouts. S2 ends at 150k in P02 and 100k in the frozen chain. Subsequent stages inherit different predecessor checkpoints and sampling histories. The frozen run also has 100k evaluations at S1 and S5, which have no P02 equivalent. The matched tables control layout IDs and report checkpoint role explicitly. They do not isolate a causal effect of the longer S2 budget or measure performance on unseen layouts. [Frozen chain audit and results](task13-23-full-chain-closing.md)

## Actual effort and matching proposals

| Separate allocation | Training decisions | Scored TUNING episodes |
| --- | ---: | ---: |
| Existing PPO policy search and probes | 5,400,000 | 6,000 |
| Existing unwrapped APF policy search | 0 | 6,000 |
| Existing shared-layer tuning and APF sensitivity | 0 | 3,240 |
| Frozen chain development | 3,250,000 | 3,800 |
| P02 chain development | 3,500,000 | 3,200 |

P02 recorded exactly **3,500,000 logged rollout decisions**, including 250,000 in X1. Its 3,200 valid scored evaluation episodes accounted for **483,236 scored decisions**. Vector-slot padding and auto-reset work are outside that scored total. The exact all-worker step count including that extra work was not recovered from the summary. The scheduler spanned **13 h 34 min 28 s** by its UTC events, including **10 h 23 min 4 s** of logged rollout windows and **3 h 2 min 22 s** of evaluation windows. Historical confirmations and unused proposals remain outside these TUNING totals.

The completed 3,200-case P02 allocation is the matching cap. It matches scored exposure, with PPO learner steps and compute reported separately.

- **APF proposal.** Up to **12 fixed shared coefficient sets** on 50 TUNING layouts in each main family gives **3,000 cases**. Four sets designated before execution could receive 50 descriptive X1 cases each, giving **3,200**. X1 coverage stays outside the selection comparison for that proposal. Current APF selection remains unchanged.
- **Layer proposal.** Up to **four fixed shared configurations** evaluated on 20 matched layouts × six families × one APF and five frozen-chain PPO policies gives **2,880 layer-on cases** and leaves **320** of the cap unspent. Reuse verified matching off-arm cases. Any missing references require separate approval and ledger entries. No layer is currently selected.

Neither proposal ran. No new training or holdout evaluation was started during closure. Real-world transfer, comparative held-out performance, and repeatability beyond the observed runs remain unverified.

## Reproduce the read-only audit

In the existing offline CPU runtime, mount the workspace read-only and write audit outputs to a separate evidence directory. This command loads and verifies checkpoint files and reads saved TUNING journals.

```bash
/usr/bin/python3 -B tests/task13-23-audit.py --p02-chain \
  --root results/task15-4-p02-chain --output /evidence
```
