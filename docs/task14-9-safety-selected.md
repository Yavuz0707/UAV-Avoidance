# Task 14.9 matched safety-layer delta gate

**No configuration was eligible under either rule.** The post-hoc amendment was committed as `91861092a55fdd57f45ddd47b91754d1be08ca73` before the delta audit. The registered TUNING cohort remained layouts 200000–200009. The audit joined the 360 saved layer-off cases to each candidate’s 360 scored layer-on cases by policy, family and layout, using the published frozen checkpoints. All 1,080 layer-on outcomes were present with zero faults and startup retries. The original sweep protocol digest was verified against its recorded Git revision. [Protocol and amendment](task14-7-safety-layer-protocol.md) · [Original sweep analysis and per-seed results](task14-8-safety-layer-results.md) · [Local mechanical delta audit](../results/task14-9-safety-closing/delta-gate.json)

## Original and amended results

The original gate excluded a candidate if either method had a flagged S1–S5 cell. The amended gate excludes a candidate when a main-family cell clear with the layer off gains a flag with the layer on. APF has ten cases per family. PPO has five frozen training seeds on those same ten layouts and pools them into 50 cases per family. X1 is reported separately. **C** means collapse (≤20% strict goals) and **N** means non_solving (≥50% timeouts).

| Candidate | Original flagged APF cells | Original flagged PPO cells | Amended blockers introduced by layer | Original / amended |
| --- | --- | --- | --- | --- |
| L00 | S1 N, S5 C | S2 N, S5 C | APF S5 C and PPO S2 N | Fail / Fail |
| L01 | S1 N, S5 C | S2 N, S5 C | APF S5 C and PPO S2 N | Fail / Fail |
| L02 | S1 N, S5 C | S2 N, S5 CN | APF S5 C and PPO S2 N | Fail / Fail |

Each outcome cell below shows **strict goals / timeouts**, followed by the flag when present.

| Method and family | Layer off | L00 | L01 | L02 |
| --- | --- | --- | --- | --- |
| APF S1, out of 10 | 5 / 5 N | 5 / 5 N | 5 / 5 N | 5 / 5 N |
| APF S5, out of 10 | 4 / 4 | 2 / 4 C | 2 / 4 C | 2 / 4 C |
| PPO S2, out of 50 | 16 / 10 | 19 / 26 N | 18 / 28 N | 15 / 33 N |
| PPO S5, out of 50 | 3 / 0 C | 5 / 21 C | 5 / 16 C | 4 / 25 CN |
| APF X1, out of 10 | 4 / 6 N | 4 / 6 N | 4 / 6 N | 4 / 6 N |
| PPO X1, out of 50 | 26 / 4 | 27 / 14 | 27 / 13 | 24 / 16 |

The matched reference establishes that APF S1 non_solving and PPO S5 collapse were inherited. APF S5 and PPO S2 were both clear with the layer off. All candidates introduced a flag in both cells. L02 also introduced a timeout flag in PPO S5 on top of the inherited collapse. The cell-level amendment treats PPO S5 as already flagged. A stricter audit that disqualifies each newly triggered flag type would give L02 one more failure and leave all three configurations ineligible. No other main-family cells were flagged on either arm. X1 APF’s timeout flag was inherited for all candidates and did not enter the gate.

The registered order remains lower violations, higher strict success and then lower decision latency, with within-spread comparisons unchanged. The eligible set was empty, so there was no ranking, tie or cycle to resolve. No configuration was selected. Confirmation and its paired removal experiment remain unopened.

## Threshold sensitivity and proposed APF extension

The APF cells use ten layouts, so one episode moves a rate by ten percentage points. On all three layer settings, the inherited APF S1 timeout flag (5/10) and the newly triggered APF S5 collapse flag (2/10) sit exactly on their cutoffs. The S1 flag survives **5 of 10** single-layout deletions. The S5 flag survives **2 of 10**. Both classifications are sensitive to the sampled layouts. The S5 transition represents two previously successful cases ending in physical contact. That paired change is observed even though the threshold classification is fragile.

Illustrative 95% Wilson intervals under an independent-layout binomial model are **23.7–76.3%** for APF S1 timeout rate, **5.7–51.0%** for APF S5 layer-on goal rate (off **16.8–68.7%**) and **31.3–83.2%** for inherited X1 APF timeouts. All three intervals span their respective cutoffs. X1’s flag survives every single-layout deletion. These intervals describe small-sample uncertainty under the stated model. The layouts were fixed for tuning, and the intervals do not establish held-out rates or negate registered flags.

For PPO, the five outcomes on a given layout were removed together in the sensitivity audit. The new S2 timeout flag and inherited S5 collapse flag survive all ten single-layout deletions for each configuration. L02’s supplemental S5 timeout flag is at **25/50** and survives **7 of 10** deletions. These are descriptive sensitivity checks. Pooling 50 PPO episodes does not create 50 distinct layouts.

**Proposal pending approval.** Extend APF coverage to all 50 TUNING layouts for each of the three fixed layer settings, as a separately registered sensitivity analysis. The 50-layout layer-off C04 outcomes already exist (300 across six families). This would use **720 additional layer-on episodes** (3 settings × 6 families × 40 additional layouts), bringing layer-on TUNING to **1,800** scored cases. No new layer settings or APF/PPO training would be needed. APF would gain 40 unique layouts per family while PPO would still use ten, so this would assess APF threshold sensitivity and leave the registered matched method comparison separate. It would not resolve the PPO S2 blocker. No expansion was run or approved by this task.

## Effort ledger and limits

| Item | Existing effort | Task 14.9 addition |
| --- | ---: | ---: |
| Layer configurations | 3 | 0 |
| Scored layer-on TUNING episodes | 1,080, including 120 reused sanity cases | 0 |
| Layer-on TUNING simulator decisions | 215,117 | 0 |
| Historical matched layer-off episodes reused | 360 | 0 new |
| CONFIRMATION and test episodes | 0 | 0 |

The saved audit is restricted to the frozen policies and registered TUNING cohort. Held-out performance, suitability as a shared layer, the cause of the added PPO timeouts, and APF layer-on results at 50 layouts remain unverified. [Local effort ledger](../results/task14-9-safety-closing/effort-ledger.json)

The network-disabled regression suite passed **287 unit and benchmark tests**, three live interface checks, two Transport integration cases and **15 Gazebo regressions** in **92 seconds**. Five sealed-layout cases and four tests that require a CartPole training fixture were skipped. Only the main development container remained running. [Regression log](../results/task14-9-safety-closing/tests.log)
