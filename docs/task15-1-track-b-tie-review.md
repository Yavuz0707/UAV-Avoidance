# Task 15.1 safety-layer outcome and APF tie review

Track A scored **2,160/2,160** episodes and selected no layer. Track B scored **2,400/2,400** new episodes and stopped successfully with `paused_tie`, `owner_review: true` and `selected: null`. The review used saved TUNING journals from the immutable protocol snapshot `0d35c8e`. Track C remains queued with zero decisions and episodes. [Registered protocol](task15-0-improvement-round-protocol.md) · [Queue result](../results/task15-0-improvement/summary.json) · [Read-only audit](../results/task15-1-track-b-review/audit.json)

## Track A outcome

On the registered ten shared layouts per family, the layer-off reference has **10/50 PPO S2 timeouts** and **4/10 APF S5 strict goals**. Both cells originally cleared the gate. All four settings newly flagged PPO S2 non_solving. Three settings also newly flagged APF S5 collapse.

| Setting | PPO S2 timeouts / 50 | PPO S2 violations / 50 (off 24) | APF S5 goals / 10 | PPO S5 timeouts / 50 (off 0) | New delta blockers |
| --- | ---: | ---: | ---: | ---: | --- |
| L03 | 29 | 3 | 2 | 22 | PPO S2 non_solving, APF S5 collapse |
| L04 | 29 | 2 | 3 | 12 | PPO S2 non_solving |
| L05 | 29 | 3 | 2 | 18 | PPO S2 non_solving, APF S5 collapse |
| L06 | 31 | 4 | 2 | 17 | PPO S2 non_solving, APF S5 collapse |

The original gate additionally flags inherited APF S1 non_solving (5/10 timeouts) and inherited PPO S5 collapse (3/50 layer-off goals, 5/50, 5/50, 6/50 and 4/50 with the layer). APF X1 retains its inherited 6/10 timeout flag and is supplemental. PPO X1 has neither flag. The original and amended rankings are empty. L04 cleared the new APF S5 flag, while the PPO S2 timeout blocker persisted despite fewer violations than layer-off.

The following aggregates include X1. Each setting has 60 APF and 300 PPO episodes. Layer-off has 9 APF violations and 15 APF timeouts, and 126 PPO violations and 22 PPO timeouts on the same cases. Intervention and fallback rates use decisions as the denominator. Post-intervention outcomes are temporal tallies of contact/zone/boundary.

| Setting | Method | Violations | Timeouts | Intervention % | Fallback % | Post-intervention contact / zone / boundary | Mean layer ms |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| L03 | APF | 11 | 15 | 1.39 | 1.32 | 11/0/0 | 0.456 |
| L03 | PPO | 59 | 82 | 25.25 | 13.41 | 20/7/26 | 0.536 |
| L04 | APF | 10 | 15 | 1.19 | 1.08 | 10/0/0 | 0.512 |
| L04 | PPO | 71 | 70 | 24.04 | 9.68 | 35/10/19 | 0.591 |
| L05 | APF | 11 | 15 | 1.09 | 1.01 | 11/0/0 | 0.730 |
| L05 | PPO | 68 | 73 | 23.17 | 13.78 | 29/9/23 | 0.838 |
| L06 | APF | 11 | 15 | 1.09 | 1.01 | 11/0/0 | 0.406 |
| L06 | PPO | 73 | 69 | 20.25 | 13.29 | 27/9/25 | 0.410 |

### APF-only 50-layout sensitivity

The 720 added episodes completed L00–L02 on 50 APF C04 layouts per family by reusing the saved first ten. Across the full sample only S5 changed its outcome on any paired case. Each setting turned **six strict goals into contacts**. L02 also turned one contact into a timeout. The 16/50 S5 goals with each setting clear the collapse cutoff, while the original matched ten-layout subset had 2/10 and was flagged. The 50-layout result measures sensitivity and leaves the registered shared ten-layout gate intact.

Each cell shows **strict goals / contact / zone / boundary / timeout**. **N** flags non_solving on X1, which remains outside eligibility. No arm is flagged in S1–S5 at 50 layouts.

| Family | C04 off | L00 | L01 | L02 |
| --- | --- | --- | --- | --- |
| S1 | 29/0/0/0/21 | 29/0/0/0/21 | 29/0/0/0/21 | 29/0/0/0/21 |
| S2 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 |
| S3 | 15/35/0/0/0 | 15/35/0/0/0 | 15/35/0/0/0 | 15/35/0/0/0 |
| S4 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 |
| S5 | 22/18/0/0/10 | 16/24/0/0/10 | 16/24/0/0/10 | 16/23/0/0/11 |
| X1 | 20/0/0/0/30 N | 20/0/0/0/30 N | 20/0/0/0/30 N | 20/0/0/0/30 N |

On this expanded APF sample, intervention rates were **1.61%, 1.38% and 2.28%** for L00–L02, with fallback rates **1.49%, 1.32% and 1.73%**. Layer compute averaged **0.353, 0.349 and 0.362 ms**, respectively. Contact endings following an intervention numbered **59, 59 and 58**, with zero zones or boundary endings. [Track A evidence](../results/task15-0-improvement/A/summary.json)

## Track B outcomes

**B00 is a report alias for the incumbent C04**, which the scheduler stores as `C04`. Its 300 saved cases match the exact same layouts 200000–200049 and were reused at zero new cost. Each family cell contains 50 episodes and each pooled cell 300. The outcome tuple is **strict goals / contact / zone / boundary / timeout**. **C** flags collapse (≤10 goals), **N** flags non_solving (≥25 timeouts). These thresholds are applied per family. Unmarked cells clear both. B02 alone fails the main-five gate, for S5 collapse. The B00, B01 and B02 X1 timeout flags are supplemental.

| Variant | S1 | S2 | S3 | S4 | S5 | X1 | Pooled |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B00 (C04) | 29/0/0/0/21 | 50/0/0/0/0 | 15/35/0/0/0 | 50/0/0/0/0 | 22/18/0/0/10 | 20/0/0/0/30 N | 186/53/0/0/61 |
| B01 | 28/0/0/0/22 | 50/0/0/0/0 | 16/34/0/0/0 | 50/0/0/0/0 | 16/24/0/0/10 | 20/0/0/0/30 N | 180/58/0/0/62 |
| B02 | 28/0/0/0/22 | 50/0/0/0/0 | 17/33/0/0/0 | 50/0/0/0/0 | 9/31/0/0/10 C | 20/0/0/0/30 N | 174/64/0/0/62 |
| B03 | 33/0/0/0/17 | 50/0/0/0/0 | 21/29/0/0/0 | 50/0/0/0/0 | 28/18/0/0/4 | 47/0/1/0/2 | 229/47/1/0/23 |
| B04 | 33/0/0/0/17 | 50/0/0/0/0 | 21/29/0/0/0 | 50/0/0/0/0 | 27/19/0/0/4 | 50/0/0/0/0 | 231/48/0/0/21 |
| B05 | 36/5/0/0/9 | 50/0/0/0/0 | 18/32/0/0/0 | 50/0/0/0/0 | 25/19/0/0/6 | 34/0/0/0/16 | 213/56/0/0/31 |
| B06 | 37/5/0/0/8 | 50/0/0/0/0 | 20/30/0/0/0 | 50/0/0/0/0 | 26/20/0/0/4 | 35/0/1/0/14 | 218/55/1/0/26 |
| B07 | 33/0/0/0/17 | 50/0/0/0/0 | 21/29/0/0/0 | 50/0/0/0/0 | 14/31/0/0/5 | 44/0/1/0/5 | 212/60/1/0/27 |
| B08 | 35/4/0/0/11 | 50/0/0/0/0 | 19/31/0/0/0 | 50/0/0/0/0 | 11/33/0/0/6 | 31/0/0/0/19 | 196/68/0/0/36 |

### Paired comparison with C04

Each cell is **old events removed / new events added** using the same layout ID. The incumbent recorded 35 S3 contacts, 21 S1 timeouts and 30 X1 timeouts. Every variant removed one to six S3 contacts without adding a new S3 contact. B04 removed all X1 timeouts and recorded 50 strict successes on those layouts. B05, B06 and B08 reduced S1 timeouts while adding five, five and four S1 contacts, respectively. B07 and B08 also increased S5 contacts to 31 and 33 from 18. These trade-offs matter alongside the pooled ranking.

| Variant | S3 contacts removed / added | S1 timeouts removed / added | X1 timeouts removed / added |
| --- | --- | --- | --- |
| B01 | 1/0 | 0/1 | 0/0 |
| B02 | 2/0 | 0/1 | 0/0 |
| B03 | 6/0 | 4/0 | 28/0 |
| B04 | 6/0 | 4/0 | 30/0 |
| B05 | 3/0 | 13/1 | 14/0 |
| B06 | 5/0 | 15/2 | 16/0 |
| B07 | 6/0 | 4/0 | 25/0 |
| B08 | 4/0 | 11/1 | 11/0 |

### Registered ranking and tie

The paired modulo-five blocks use six equal family weights. Rates are means in percent and ranges in percentage points. Latency covers policy plus step wall time. All B01 comparisons reach latency because violations and strict success are within the registered spread for those pairs. Its first tier therefore does not demonstrate better avoidance. Its point estimate has 58 violations versus 53 for C04, and 180 goals versus 186. The measurements were collected in different time windows, and C04 is historical. No controlled timing replication separates compute differences from host conditions.

| Registered tier | Variant | Violation % mean / range | Strict success % mean / range | Active ms mean / range |
| --- | --- | --- | --- | --- |
| 1 | B01 | 19.33 / 13.33 | 60.00 / 26.67 | 45.205 / 0.416 |
| 2 | B03 | 16.00 / 16.67 | 76.33 / 25.00 | 46.060 / 0.286 |
| 3 | B04 | 16.00 / 16.67 | 77.00 / 23.33 | 47.547 / 0.774 |
| 3 | B05 | 18.67 / 15.00 | 71.00 / 25.00 | 48.285 / 0.337 |
| 3 | B07 | 20.33 / 13.33 | 70.67 / 18.33 | 48.048 / 0.739 |
| 4 | B06 | 18.67 / 16.67 | 72.67 / 23.33 | 48.701 / 0.368 |
| 5 | B08 | 22.67 / 8.33 | 65.33 / 15.00 | 49.421 / 0.261 |
| 6 | B00 (C04) | 17.67 / 16.67 | 62.00 / 31.67 | 50.523 / 0.647 |
| Ineligible | B02 | 21.33 / 10.00 | 58.00 / 23.33 | 45.655 / 0.375 |

The tied tier is **B04, B05, B07**. The pairwise tie edges are **B04–B05**, **B04–B07**, **B05–B07** and **B06–B07**. The latter crosses tiers because the spread-aware pairwise indifference relation is not transitive. There is no comparison cycle. The protocol states, “An eligible pair tied across all metrics or an unresolved cycle pauses the queue for owner approval.” B01’s unique first tier therefore does not authorize selection or Track C. [Track B evidence](../results/task15-0-improvement/B/summary.json)

## Two post-hoc options for owner approval

Both proposals apply only to the four registered tied comparisons and preserve every strict comparison. They use the saved TUNING results and would spend **zero** new episodes. Each gives the same hypothetical complete order on these results, **B01 → B03 → B04 → B05 → B06 → B07 → B08 → B00**. This calculation does not change the registered tiers or select a candidate.

1. **Paired layout-block wins in the registered metric order.** On a tied pair, count wins across the same five blocks on violations. Use strict success and then latency only if the earlier vote counts tie. The first-listed candidate wins the violation vote in all four pairs (B04–B05 **4:1**, B04–B07 **4:0** with one block tied, B05–B07 **3:2**, B06–B07 **3:2**). This keeps the violation criterion first and preserves pairing. If separately adopted for PPO or the layer, retain their registered seed and method weights per block so repeated seeds do not act as independent layouts. A 3:2 result is an operational tie-break, with no demonstrated statistical separation.
2. **Lowest worst-family strict failure count.** On a tied pair, use the larger non-goal count of each candidate’s six families, then prefer the candidate with the smaller maximum. B04, B05, B06 and B07 have worst-family non-goal counts of **29, 32, 30 and 36** out of 50. This places a premium on the weakest family even after the violation comparison is tied. An equivalent PPO or layer rule would need to use failure rates with their registered family scope and seed or method weights. Changing which families count would require separate approval. Track A stays ineligible under either option because tie-breaks leave eligibility intact.

No amendment, tie-break or queue restart was applied. Any approved rule must be recorded as post-hoc before use. A unique TUNING selection still requires separate owner authorization for CONFIRMATION.

## Effort and verification limits

| Track | New scored episodes | Logged scored decisions | Recovered startup retries | Failed episode attempts |
| --- | ---: | ---: | ---: | ---: |
| A | 2,160 | 422,244 | 1 | 0 |
| B | 2,400 | 479,370 | 11 | 0 |
| C | 0 | 0 | 0 | 0 |

B07 crossed its attempt budget after four startup retries by episode 168. A second attempt resumed its outstanding cases. Six same-layout startups were recovered for B07 in total, and all 300 scored cases were retained. The saved monotonic duration is **65 min 49 s** for Track B and **27 min 32 s** for Track A's last session. The UTC event spans are **68 min 59 s** and **27 min 7 s** respectively. Track A has two recorded scheduler starts. The earlier interruption's cause, the clock differences and Track A's total active wall time are unverified. The audit checked all new scored identifiers against the plan, without reissuing any episode.

No new experiment, APF promotion, PPO probe, CONFIRMATION or test split was run in Task 15.1. Statistical separation within tied comparisons, controlled timing, and held-out performance remain unverified.

The post-commit network-disabled suite passed **287 unit and benchmark tests**, three live interface checks, two Transport integrations and **15 Gazebo regressions** in **77 seconds**. It skipped five sealed-layout tests and four cases requiring a CartPole-training fixture. Only the main development container remained running. [Offline test log](../results/task15-1-track-b-review/tests.log)
