# Task 14.5 APF finalist closure

The finalist phase finished with **no eligible configuration and no selection**. Each of the six finalists produced 300 unique TUNING outcomes, 50 per family. The audit reproduced the saved means, spreads, flags and pairwise ties from the original episodes. The original 120 episodes per finalist were carried forward byte for byte, with 180 additional episodes per finalist. All 1,080 reserved episodes scored, with two recovered startup retries and zero failed episode attempts. The finalist process exited successfully. [Audit and effort evidence](../results/task14-5-apf-closing/audit.json)

## Final validity gate

The registered protocol states:

> At full TUNING flag a family **non_solving** at ≥50% timeouts and **collapse** at ≤20% strict success. A candidate is eligible for selection only with all required valid episodes and neither flag in any family.

The thresholds are inclusive. On 50 layouts, 25 or more timeouts trigger non_solving and 10 or fewer strict successes trigger collapse. All finalists cleared completeness. The table lists every flagged family and includes its strict successes and timeouts. Families absent from a row cleared both thresholds.

| Finalist | Non_solving families, timeouts / 50 (strict successes) | Collapse families, strict successes / 50 |
| --- | --- | --- |
| C08 | S1 30 (20), S2 33 (17), X1 30 (20) | None |
| C03 | S1 50 (0), S2 50 (0), S3 26 (2), S4 44 (6), S5 50 (0), X1 47 (3) | S1 0, S2 0, S3 2, S4 6, S5 0, X1 3 |
| C06 | S1 30 (20), X1 30 (20) | None |
| C10 | S1 30 (20), S2 39 (11), X1 30 (20) | None |
| C04 | X1 30 (20) | None |
| C12 | S1 30 (20), X1 30 (20) | None |

**X1 reached the timeout cutoff for every candidate.** C04 had one flagged family, X1. C03 had both flags in all six families. The full table retains successes, physical contacts, zone endings, flight-boundary endings, timeouts and both flags for all 36 candidate-family rows. [Finalists by family](../results/task14-5-apf-closing/finalists-by-family.csv) · [Registered gate](task14-1-apf-tuning-protocol.md)

## Pooled comparison

These are the registered equal-family means and max-minus-min ranges across the five paired layout blocks. Rate ranges are in percentage points. The descriptive tiers apply the original spread-aware comparator to all complete finalists to show their relative outcomes. The eligible ranking is empty.

| Descriptive tier | Candidate | Violations %, mean / range | Strict success %, mean / range | Active latency ms, mean / range |
| ---: | --- | ---: | ---: | ---: |
| 1 | C04 | 17.67 / 16.67 | 62.00 / 31.67 | 50.523 / 0.647 |
| 2 | C06 | 12.33 / 10.00 | 54.00 / 38.33 | 53.579 / 0.293 |
| 2 | C08 | 5.33 / 8.33 | 48.67 / 35.00 | 53.177 / 1.061 |
| 2 | C10 | 15.33 / 10.00 | 44.33 / 31.67 | 53.544 / 0.530 |
| 3 | C12 | 18.00 / 5.00 | 53.67 / 26.67 | 56.557 / 1.631 |
| 4 | C03 | 7.33 / 11.67 | 3.67 / 10.00 | 49.274 / 0.518 |

C06, C08 and C10 tied in every pair within tier 2. The C04 descriptive first tier carries no selection status. The pooled violation count alone is sensitive to timeouts. C03 recorded only 22 violations but 267 timeouts and 11 goals across 300 layouts. [Pooled metrics](../results/task14-5-apf-closing/pooled-finalists.csv) · [Pairwise comparisons](../results/task14-5-apf-closing/pairwise-finalists.csv)

## Matched PPO comparison

The shared 20-layout comparison uses seeds **200000–200019**, which both methods actually scored. The PPO results are the S5 final checkpoint on S1–S5 and the separate X1 final checkpoint on X1. The APF sequence is C03, C04, C06, C08, C10, C12. The PPO sequence is training seeds 0–4. Entries show strict goals out of 20. The CSV includes contacts, zones, boundaries and timeouts under the same layout definitions.

| Family | APF finalists | PPO final checkpoints |
| --- | --- | --- |
| S1 | 0, 11, 8, 8, 8, 8 | 19, 19, 16, 18, 15 |
| S2 | 0, 20, 13, 8, 6, 18 | 0, 12, 14, 0, 7 |
| S3 | 1, 6, 8, 9, 8, 8 | 18, 14, 7, 1, 17 |
| S4 | 2, 20, 16, 17, 15, 16 | 16, 19, 11, 11, 12 |
| S5 | 0, 8, 10, 8, 10, 7 | 0, 5, 4, 0, 0 |
| X1 | 1, 8, 8, 8, 8, 8 | 8, 5, 11, 6, 10 |

Task 13.23 also supplies 50 matched layouts for the final checkpoint on each of S5 and X1. On S5, the six APF values are **0, 22, 28, 22, 28, 21** versus PPO **0, 14, 9, 0, 0**. On X1 they are **3, 20, 20, 20, 20, 20** versus PPO **14, 12, 24, 10, 14**. The X1 comparison includes the registered separate PPO branch. These results describe the frozen policies and TUNING layouts. APF configurations and PPO training seeds are different sources of variation. The 50-layout APF eligibility gate applies across all six families. PPO's selection gate was applied to the S2/S5 probes, while the full chain reported stage-end flags descriptively. Applying a common full-layout criterion would need additional matched evidence, including PPO layouts currently unscored at 50 for four families. No method-wide ranking follows from this comparison. [Matched metrics and underlying arm counts](../results/task14-5-apf-closing/matched-ppo-apf.csv) · [PPO chain closing](task13-23-full-chain-closing.md)

## Registered disposition and effort

The protocol prescribes:

> If all candidates are ineligible or the final rank is shared, report that result and leave confirmation pending.

The budget is exhausted. The ledger records **21 APF configurations, 3,600 scored TUNING episodes and 853,086 environment decisions**, split into 585,365 screening and 267,721 expansion decisions. The expansion took about **39 min 49 s wall time**. Recorded worker time across screening and expansion was about **16 h 35 min**, excluding the 60 scored sanity cases whose historical worker times were unavailable. The original screening elapsed span included downtime. The reference PPO tuning and probe allocation was **3,600 scored episodes and 4.4M training decisions**. The PPO full chain's **3.25M training decisions and 3,800 evaluation episodes** were a separate expenditure.

The registered result is to leave selection and confirmation pending. If the owner wants a different comparison, two separately approved post-hoc options are available.

1. **Report a gate-failing descriptive reference.** Approve use of the top descriptive tier while explicitly preserving its gate failure and the official null selection. A TUNING-only report requires zero new episodes. Any later confirmation would need a separately approved amendment because this candidate failed eligibility. This keeps the 3,600 matched allocation and changes the status of the comparison. PPO's probe gates and the chain's descriptive flags should stay distinct in reporting.
2. **Extend the candidate search under a new budget.** Preserve the original result and require a new registered design and ledger, ideally a jointly specified gate for future matched APF and PPO evaluation. Each new complete APF candidate would cost **300 additional scored TUNING episodes**. Such work would exceed the currently matched budget and would need a corresponding allocation or explicit disclosure of unequal effort.

No option was selected, and the protocol remains unchanged. A tuned eligible APF baseline, gate performance for PPO on all six full 50-layout pools, comparative held-out performance and real-world behavior remain unverified. No new tuning or confirmation or test evaluation was run.

The post-commit offline suite passed **276 unit and benchmark tests, two Transport integrations and 15 Gazebo regressions** in 38 seconds. Five sealed-layout cases and four tests with a CartPole training fixture were skipped. [Test log](../results/task14-5-apf-closing/tests.log)
