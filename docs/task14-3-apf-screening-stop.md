# Task 14.3 APF screening stop

The detached sweep completed all **2,520 screening episodes** across 21 complete candidates and paused before selecting finalists. **1,080 of 3,600 scored TUNING episodes remain reserved**. The container exited with status 0. The audit re-scored each original candidate from its saved episode rows and reproduced every saved block metric, per-family count, and screening ranking. Sixty default sanity episodes were incorporated once. There were 11 recovered startup retries and zero failed scored episode attempts. [Audit totals](../results/task14-3-apf-screening/audit.json) · [Sweep plan](task14-2-sweep-plan.md)

## Registered rule and observed stop

The protocol states:

> If a tied group crosses the finalist cutoff, advance only candidates strictly above it and pause for resolution before spending reserved finalist episodes.

The sweep plan also states:

> If the finalist cutoff is unresolved, record candidates strictly above it and pause the expansion.

The scheduler runs pairwise comparisons over complete screening candidates. For each metric, it treats a mean difference within the larger of the two five-block ranges as a tie and proceeds to the next metric. Its ranking function admits a candidate into the next tier only when no remaining candidate beats it. With the pair-dependent tolerance, the observed preferences formed a cycle and **every candidate had at least one incoming loss**. The scheduler therefore produced **no first tier**, an unresolved pool of 21 and an empty `above_cutoff` list. A lack of complete candidates or the 50-layout validity gate did not trigger the stop. Of 210 pairwise comparisons, 38 were decided by violations, 14 by strict success, 115 by active-decision latency and 43 tied on all three metrics. C07 lost to every other candidate. The remaining 20 formed one mutually reachable component of the preference graph. An empty ranking does not mean all 21 tied pairwise.

| Registered pairwise result | Why |
| --- | --- |
| C00 beats C03 | The violation gap of 11.67 percentage points is within a 12.50-point spread threshold. C00 then wins by 50.83 points in strict success against a 29.17-point threshold. |
| C03 beats C08 | The violation and success gaps, 1.67 and 45.00 points, meet their tie tolerances of 8.33 and 45.83. C03's latency advantage is 10.706 ms against a 2.246 ms threshold. |
| C08 beats C00 | C08 has a 13.33-point lower violation mean, larger than the 12.50-point threshold. |

The prescribed action is to leave expansion paused with the reserved episodes untouched. The protocol specifies how to handle a cutoff pause and gives no approved resumption rule for this comparison cycle. [Registered protocol](task14-1-apf-tuning-protocol.md) · [Executed scheduler](../tests/task14-2-apf-sweep.py) · [All pairwise decisions](../results/task14-3-apf-screening/pairwise-comparisons.csv)

## Screening tables and pooled results

The family table contains all 126 candidate-family rows with strict successes, contact, zone and boundary counts, timeouts, and collapse and non_solving indicators. Each row has 20 unique layouts. All 21 candidates show at least one screening indicator. X1 had 20 screening non_solving flags and S1 had 19. These are diagnostics at 20 layouts. The registered eligibility gate needs 50 per family and was never applied for selection. [Per-candidate and family table](../results/task14-3-apf-screening/screening-by-family.csv)

The pooled table reports equal-family means and the maximum minus minimum across the five registered paired blocks. Each cell gives **mean / range**, with the ranges for rates in percentage points. Pairwise wins and losses describe the registered comparisons. Every pooled rank is unresolved.

| Candidate | Violations %, mean / range | Strict success %, mean / range | Active latency ms, mean / range | Pairwise wins / losses / ties |
| --- | ---: | ---: | ---: | ---: |
| C00 | 18.33 / 12.50 | 54.17 / 29.17 | 42.814 / 0.570 | 18 / 1 / 1 |
| C01 | 18.33 / 12.50 | 47.50 / 37.50 | 43.371 / 0.565 | 17 / 1 / 2 |
| C02 | 18.33 / 12.50 | 54.17 / 29.17 | 43.932 / 0.933 | 16 / 2 / 2 |
| C03 | 6.67 / 8.33 | 3.33 / 8.33 | 43.912 / 1.035 | 6 / 14 / 0 |
| C04 | 16.67 / 16.67 | 60.83 / 41.67 | 44.541 / 0.572 | 17 / 2 / 1 |
| C05 | 20.83 / 12.50 | 55.00 / 33.33 | 54.108 / 5.780 | 6 / 6 / 8 |
| C06 | 13.33 / 20.83 | 52.50 / 50.00 | 53.931 / 1.297 | 7 / 5 / 8 |
| C07 | 52.50 / 25.00 | 46.67 / 20.83 | 54.379 / 2.153 | 0 / 20 / 0 |
| C08 | 5.00 / 8.33 | 48.33 / 45.83 | 54.617 / 2.246 | 16 / 2 / 2 |
| C09 | 25.83 / 12.50 | 49.17 / 25.00 | 54.931 / 1.024 | 6 / 9 / 5 |
| C10 | 14.17 / 12.50 | 45.83 / 41.67 | 53.499 / 0.979 | 9 / 4 / 7 |
| C11 | 23.33 / 16.67 | 49.17 / 25.00 | 53.705 / 1.692 | 7 / 5 / 8 |
| C12 | 16.67 / 8.33 | 54.17 / 29.17 | 53.354 / 1.415 | 8 / 6 / 6 |
| C13 | 18.33 / 12.50 | 54.17 / 29.17 | 54.633 / 1.388 | 7 / 6 / 7 |
| C14 | 18.33 / 12.50 | 54.17 / 29.17 | 53.089 / 1.368 | 10 / 5 / 5 |
| C15 | 18.33 / 12.50 | 54.17 / 29.17 | 55.305 / 1.079 | 7 / 9 / 4 |
| C16 | 18.33 / 12.50 | 54.17 / 29.17 | 65.782 / 4.392 | 2 / 14 / 4 |
| C17 | 18.33 / 12.50 | 48.33 / 37.50 | 67.056 / 1.151 | 2 / 14 / 4 |
| C18 | 18.33 / 12.50 | 54.17 / 29.17 | 66.832 / 1.057 | 2 / 14 / 4 |
| C19 | 18.33 / 12.50 | 54.17 / 29.17 | 67.177 / 0.761 | 2 / 14 / 4 |
| C20 | 19.17 / 12.50 | 53.33 / 29.17 | 66.826 / 8.183 | 2 / 14 / 4 |

The measured active latency means ranged from 42.814 ms to 67.177 ms across fixed-order candidates. C00 includes the 60 earlier default cases as registered. Run-order and machine-load effects were not independently controlled in this sweep. A latency comparison reflects policy and simulator time together. [Machine-readable pooled means, ranges and pairwise counts](../results/task14-3-apf-screening/pooled-ranking.csv)

## Approval options

1. **Close the sweep as unresolved.** The ledger ends at 21 configurations and 2,520 scored episodes, with 1,080 unspent. This preserves the preregistered evidence and leaves the APF comparison without a tuned finalist. Report that APF received fewer scored tuning episodes than the 3,600 PPO reference allocation.
2. **Approve a post-hoc, transitive advancement rule.** Use the pooled point estimates in the registered metric order to choose exactly six candidates for expansion, with an explicit deterministic fallback for exact point ties. Continue to publish all pairwise spread and tie results. Expanding six candidates consumes the 1,080 reserved episodes and stays at 21 configurations and 3,600 episodes. Keep the original full-layout gate and final ranking rules. Episode exposure remains matched in count to the PPO ledger, while changing advancement after seeing the screen reduces preregistration parity and must be disclosed. The final gate and ranking may still yield no selection.

No option was selected. Record any approved amendment as post-hoc in a separate commit before spending reserved episodes. Report the original unresolved screening result alongside any amended result. The available data leave full-layout eligibility, final ranking, the tuned PPO comparison, confirmation and test performance unverified.

The audit is read-only. Run the following in the existing network-disabled CPU image with the repository read-only and a separate writable evidence directory mounted at `/evidence`.

```bash
/usr/bin/python3 -B tests/task14-3-audit.py
```

The post-commit offline suite passed **276 unit and benchmark tests, two Transport integrations, and 15 Gazebo regression checks** in 36 seconds. Five sealed-layout fixtures and four fixtures that train a CartPole checkpoint were skipped. The sweep remained paused and all new checks used existing smoke worlds or saved evidence. [Full test log](../results/task14-3-apf-screening/tests.log)
