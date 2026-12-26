# Task 14.8 shared safety layer sweep results

The sweep exited cleanly with `finished_no_eligible` and `selected: null`. Each configuration scored 360/360 unique policy–family–layout cases. There were zero simulator faults, startup retries or missing outcomes. The read-only audit matched all 1,080 episode records to their compressed decision traces and checked all 20 model and VecNormalize hashes against the immutable snapshot and original checkpoint manifests. The recorded protocol digest matches the current protocol.

## Registered rule

> For S1–S5 separately, flag non_solving when at least 50% of the scored cases time out and flag collapse when at most 20% are strict successes. A candidate must clear both flags in every main family for **each method**, computed from 10 cases per APF cell and 50 pooled PPO cases per cell. Report the flags and counts for each PPO seed as well. X1 receives the same calculations and separate reporting, outside eligibility and ranking. A strict success is the existing strict goal outcome. The violation rate is the share ending in physical collision, restricted-zone entry or flight-boundary violation. Retain faults as unscored journal entries.

> Group by layout seed modulo five. Within each block give S1–S5 equal weight, weight APF and PPO 50:50, and give each PPO seed equal weight inside PPO. Decision latency is measured wall time for policy inference and the wrapped simulation step per decision. It includes layer compute time once. Rank eligible candidates lexicographically by lower violation rate, higher strict success rate, then lower decision latency. At each metric treat an absolute difference no greater than the larger candidate's five-block range as within spread. Continue to the next metric when within spread. If all three are within spread, the pair is tied. Report all eligible ties and any cycle in pairwise ranking. Pause on any eligible tie or cycle, or if any candidate is incomplete. Stop with no selection when no candidate is eligible. Select only the unique first eligible candidate of a completed, resolved sweep. There is no manual tie-break or extra tuning allocation.

APF and PPO must **each** pass every main-family cell. Within PPO, the five seed groups are pooled for the gate. Seed-level flags remain descriptive, and an unflagged pooled cell can contain a flagged seed. The two methods are combined with equal weights for ranking after eligibility. X1 is supplemental.

C means collapse and N means non_solving. At ten layouts the thresholds are ≤2 strict goals or ≥5 timeouts. For the 50 pooled PPO episodes they are ≤10 goals or ≥25 timeouts.

| Candidate | APF failing main-family cells | PPO pooled failing main-family cells | X1 flags (separate) |
| --- | --- | --- | --- |
| L00 | S1 N (5/10 goals, 5/10 timeouts); S5 C (2/10 goals, 4/10 timeouts) | S2 N (19/50 goals, 26/50 timeouts); S5 C (5/50 goals, 21/50 timeouts) | APF C04 N (4/10 goals, 6/10 timeouts); PPO pooled – (27/50 goals, 14/50 timeouts) |
| L01 | S1 N (5/10 goals, 5/10 timeouts); S5 C (2/10 goals, 4/10 timeouts) | S2 N (18/50 goals, 28/50 timeouts); S5 C (5/50 goals, 16/50 timeouts) | APF C04 N (4/10 goals, 6/10 timeouts); PPO pooled – (27/50 goals, 13/50 timeouts) |
| L02 | S1 N (5/10 goals, 5/10 timeouts); S5 C (2/10 goals, 4/10 timeouts) | S2 N (15/50 goals, 33/50 timeouts); S5 CN (4/50 goals, 25/50 timeouts) | APF C04 N (4/10 goals, 6/10 timeouts); PPO pooled – (24/50 goals, 16/50 timeouts) |

Every main-family cell absent from the gate table cleared both thresholds for that method. The detailed tables retain every seed-level flag and result.

## Matched layer-off reference

The layer-off reference uses saved outcomes on exactly the ten sweep layouts (200000–200009). APF comes from C04 finalist TUNING. PPO comes from final S5 checkpoints on S1–S5 and each seed’s final X1 branch checkpoint on X1. The join key is policy, family and layout. Each reference was matched to all three candidates. The layer-off results are historical evaluations, with PPO running through the earlier vectorized evaluator. They are suitable for matched outcome comparisons. Cross-run wall latency is subject to scheduling and host-load differences.

| Policy | Family | Goals | Contact / zone / boundary | Timeouts | Flags |
| --- | --- | ---: | --- | ---: | --- |
| APF C04 | S1 | 5 | 0/0/0 | 5 | N |
| APF C04 | S2 | 10 | 0/0/0 | 0 | – |
| APF C04 | S3 | 3 | 7/0/0 | 0 | – |
| APF C04 | S4 | 10 | 0/0/0 | 0 | – |
| APF C04 | S5 | 4 | 2/0/0 | 4 | – |
| APF C04 | X1 | 4 | 0/0/0 | 6 | N |
| PPO pooled | S1 | 42 | 5/0/2 | 1 | – |
| PPO pooled | S2 | 16 | 16/0/8 | 10 | – |
| PPO pooled | S3 | 30 | 2/0/13 | 5 | – |
| PPO pooled | S4 | 35 | 7/0/6 | 2 | – |
| PPO pooled | S5 | 3 | 24/5/18 | 0 | C |
| PPO pooled | X1 | 26 | 3/6/11 | 4 | – |
| PPO 0 | S1 | 9 | 0/0/1 | 0 | – |
| PPO 0 | S2 | 0 | 10/0/0 | 0 | C |
| PPO 0 | S3 | 9 | 0/0/1 | 0 | – |
| PPO 0 | S4 | 9 | 0/0/1 | 0 | – |
| PPO 0 | S5 | 0 | 8/1/1 | 0 | C |
| PPO 0 | X1 | 5 | 0/0/4 | 1 | – |
| PPO 1 | S1 | 9 | 0/0/0 | 1 | – |
| PPO 1 | S2 | 5 | 1/0/4 | 0 | – |
| PPO 1 | S3 | 6 | 0/0/0 | 4 | – |
| PPO 1 | S4 | 10 | 0/0/0 | 0 | – |
| PPO 1 | S5 | 1 | 5/1/3 | 0 | C |
| PPO 1 | X1 | 4 | 1/1/2 | 2 | – |
| PPO 2 | S1 | 8 | 2/0/0 | 0 | – |
| PPO 2 | S2 | 6 | 2/0/0 | 2 | – |
| PPO 2 | S3 | 5 | 2/0/3 | 0 | – |
| PPO 2 | S4 | 5 | 5/0/0 | 0 | – |
| PPO 2 | S5 | 2 | 4/1/3 | 0 | C |
| PPO 2 | X1 | 8 | 1/1/0 | 0 | – |
| PPO 3 | S1 | 9 | 0/0/1 | 0 | – |
| PPO 3 | S2 | 0 | 1/0/1 | 8 | CN |
| PPO 3 | S3 | 1 | 0/0/9 | 0 | C |
| PPO 3 | S4 | 5 | 1/0/4 | 0 | – |
| PPO 3 | S5 | 0 | 4/2/4 | 0 | C |
| PPO 3 | X1 | 4 | 1/2/2 | 1 | – |
| PPO 4 | S1 | 7 | 3/0/0 | 0 | – |
| PPO 4 | S2 | 5 | 2/0/3 | 0 | – |
| PPO 4 | S3 | 9 | 0/0/0 | 1 | – |
| PPO 4 | S4 | 6 | 1/0/1 | 2 | – |
| PPO 4 | S5 | 0 | 3/0/7 | 0 | C |
| PPO 4 | X1 | 5 | 0/2/3 | 0 | – |

## Layer-on results and paired transitions

PPO pooled summarizes the five seed rows and should be counted once. All other rows contain ten episodes. Intervention and fallback percentages use decisions as the denominator. Post-I counts are terminal contact/zone/boundary outcomes after at least one intervention. Layer ms is the mean compute time per decision. The V −/+ column gives violation endings removed and added. T +/− gives timeouts added and removed. These are paired transitions from the same reference case. A change from one violation type to another stays a violation.

### L00

| Policy | Family | Goals | Contact / zone / boundary | Timeouts | Flags | Intervention % | Fallback n (%) | Post-I C/Z/B | Layer ms | V −/+ | T +/− |
| --- | --- | ---: | --- | ---: | --- | ---: | ---: | --- | ---: | --- | --- |
| APF C04 | S1 | 5 | 0/0/0 | 5 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.402 | 0/0 | 0/0 |
| APF C04 | S2 | 10 | 0/0/0 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.508 | 0/0 | 0/0 |
| APF C04 | S3 | 3 | 7/0/0 | 0 | – | 12.19 | 134 (11.58%) | 7/0/0 | 0.446 | 0/0 | 0/0 |
| APF C04 | S4 | 10 | 0/0/0 | 0 | – | 0.35 | 0 (0.00%) | 0/0/0 | 0.394 | 0/0 | 0/0 |
| APF C04 | S5 | 2 | 4/0/0 | 4 | C | 2.84 | 47 (2.30%) | 4/0/0 | 0.607 | 0/2 | 0/0 |
| APF C04 | X1 | 4 | 0/0/0 | 6 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.408 | 0/0 | 0/0 |
| PPO pooled | S1 | 44 | 1/0/2 | 3 | – | 6.86 | 252 (3.10%) | 1/0/1 | 0.390 | 4/0 | 2/0 |
| PPO pooled | S2 | 19 | 5/0/0 | 26 | N | 32.37 | 1759 (14.30%) | 5/0/0 | 0.629 | 19/0 | 16/0 |
| PPO pooled | S3 | 30 | 0/0/13 | 7 | – | 14.60 | 24 (0.24%) | 0/0/11 | 0.417 | 4/2 | 5/3 |
| PPO pooled | S4 | 38 | 3/0/3 | 6 | – | 11.79 | 105 (1.24%) | 3/0/2 | 0.411 | 7/0 | 5/1 |
| PPO pooled | S5 | 5 | 17/1/6 | 21 | C | 52.19 | 2609 (24.46%) | 17/1/6 | 0.837 | 24/1 | 21/0 |
| PPO pooled | X1 | 27 | 0/6/3 | 14 | – | 28.57 | 735 (7.44%) | 0/6/1 | 0.541 | 11/0 | 10/0 |
| PPO 0 | S1 | 9 | 0/0/1 | 0 | – | 0.33 | 0 (0.00%) | 0/0/1 | 0.353 | 0/0 | 0/0 |
| PPO 0 | S2 | 0 | 5/0/0 | 5 | CN | 69.30 | 1225 (54.11%) | 5/0/0 | 0.817 | 5/0 | 5/0 |
| PPO 0 | S3 | 9 | 0/0/1 | 0 | – | 3.24 | 1 (0.06%) | 0/0/1 | 0.350 | 0/0 | 0/0 |
| PPO 0 | S4 | 9 | 0/0/1 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.348 | 0/0 | 0/0 |
| PPO 0 | S5 | 0 | 3/0/0 | 7 | CN | 46.35 | 729 (30.55%) | 3/0/0 | 0.779 | 7/0 | 7/0 |
| PPO 0 | X1 | 5 | 0/0/3 | 2 | – | 17.08 | 76 (4.36%) | 0/0/1 | 0.457 | 1/0 | 1/0 |
| PPO 1 | S1 | 9 | 0/0/0 | 1 | – | 1.38 | 4 (0.22%) | 0/0/0 | 0.374 | 0/0 | 0/0 |
| PPO 1 | S2 | 6 | 0/0/0 | 4 | – | 9.48 | 43 (2.02%) | 0/0/0 | 0.508 | 5/0 | 4/0 |
| PPO 1 | S3 | 7 | 0/0/0 | 3 | – | 3.79 | 9 (0.42%) | 0/0/0 | 0.375 | 0/0 | 1/2 |
| PPO 1 | S4 | 10 | 0/0/0 | 0 | – | 1.55 | 0 (0.00%) | 0/0/0 | 0.373 | 0/0 | 0/0 |
| PPO 1 | S5 | 2 | 2/1/4 | 1 | C | 38.39 | 341 (16.43%) | 2/1/4 | 0.780 | 3/1 | 1/0 |
| PPO 1 | X1 | 4 | 0/2/0 | 4 | – | 9.53 | 50 (2.16%) | 0/2/0 | 0.449 | 2/0 | 2/0 |
| PPO 2 | S1 | 9 | 1/0/0 | 0 | – | 4.42 | 42 (2.95%) | 1/0/0 | 0.380 | 1/0 | 0/0 |
| PPO 2 | S2 | 7 | 0/0/0 | 3 | – | 15.42 | 81 (3.28%) | 0/0/0 | 0.546 | 2/0 | 1/0 |
| PPO 2 | S3 | 3 | 0/0/7 | 0 | – | 27.58 | 14 (0.65%) | 0/0/7 | 0.474 | 0/2 | 0/0 |
| PPO 2 | S4 | 7 | 3/0/0 | 0 | – | 8.61 | 70 (5.24%) | 3/0/0 | 0.410 | 2/0 | 0/0 |
| PPO 2 | S5 | 2 | 1/0/2 | 5 | CN | 55.98 | 878 (37.09%) | 1/0/2 | 0.886 | 5/0 | 5/0 |
| PPO 2 | X1 | 8 | 0/1/0 | 1 | – | 22.56 | 294 (17.83%) | 0/1/0 | 0.523 | 1/0 | 1/0 |
| PPO 3 | S1 | 9 | 0/0/1 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.369 | 0/0 | 0/0 |
| PPO 3 | S2 | 0 | 0/0/0 | 10 | CN | 17.70 | 180 (6.00%) | 0/0/0 | 0.557 | 2/0 | 2/0 |
| PPO 3 | S3 | 1 | 0/0/5 | 4 | C | 22.01 | 0 (0.00%) | 0/0/3 | 0.452 | 4/0 | 4/0 |
| PPO 3 | S4 | 6 | 0/0/0 | 4 | – | 26.85 | 16 (0.76%) | 0/0/0 | 0.469 | 5/0 | 4/0 |
| PPO 3 | S5 | 0 | 7/0/0 | 3 | C | 45.23 | 399 (23.20%) | 7/0/0 | 0.778 | 3/0 | 3/0 |
| PPO 3 | X1 | 4 | 0/2/0 | 4 | – | 43.94 | 66 (3.20%) | 0/2/0 | 0.613 | 3/0 | 3/0 |
| PPO 4 | S1 | 8 | 0/0/0 | 2 | – | 24.83 | 206 (11.02%) | 0/0/0 | 0.458 | 3/0 | 2/0 |
| PPO 4 | S2 | 6 | 0/0/0 | 4 | – | 53.33 | 230 (9.45%) | 0/0/0 | 0.736 | 5/0 | 4/0 |
| PPO 4 | S3 | 10 | 0/0/0 | 0 | – | 12.14 | 0 (0.00%) | 0/0/0 | 0.414 | 0/0 | 0/1 |
| PPO 4 | S4 | 6 | 0/0/2 | 2 | – | 14.68 | 19 (0.93%) | 0/0/2 | 0.427 | 0/0 | 1/1 |
| PPO 4 | S5 | 1 | 4/0/0 | 5 | CN | 73.72 | 262 (12.38%) | 4/0/0 | 0.954 | 6/0 | 5/0 |
| PPO 4 | X1 | 6 | 0/1/0 | 3 | – | 48.67 | 249 (11.80%) | 0/1/0 | 0.655 | 4/0 | 3/0 |

### L01

| Policy | Family | Goals | Contact / zone / boundary | Timeouts | Flags | Intervention % | Fallback n (%) | Post-I C/Z/B | Layer ms | V −/+ | T +/− |
| --- | --- | ---: | --- | ---: | --- | ---: | ---: | --- | ---: | --- | --- |
| APF C04 | S1 | 5 | 0/0/0 | 5 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.390 | 0/0 | 0/0 |
| APF C04 | S2 | 10 | 0/0/0 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.479 | 0/0 | 0/0 |
| APF C04 | S3 | 3 | 7/0/0 | 0 | – | 10.80 | 120 (10.37%) | 7/0/0 | 0.376 | 0/0 | 0/0 |
| APF C04 | S4 | 10 | 0/0/0 | 0 | – | 0.30 | 0 (0.00%) | 0/0/0 | 0.363 | 0/0 | 0/0 |
| APF C04 | S5 | 2 | 4/0/0 | 4 | C | 1.95 | 33 (1.61%) | 4/0/0 | 0.555 | 0/2 | 0/0 |
| APF C04 | X1 | 4 | 0/0/0 | 6 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.386 | 0/0 | 0/0 |
| PPO pooled | S1 | 45 | 1/0/2 | 2 | – | 5.81 | 211 (2.65%) | 1/0/1 | 0.338 | 4/0 | 1/0 |
| PPO pooled | S2 | 18 | 4/0/0 | 28 | N | 33.47 | 2382 (19.45%) | 4/0/0 | 0.553 | 20/0 | 18/0 |
| PPO pooled | S3 | 30 | 1/0/12 | 7 | – | 13.61 | 4 (0.04%) | 1/0/10 | 0.356 | 4/2 | 5/3 |
| PPO pooled | S4 | 37 | 4/0/3 | 6 | – | 11.19 | 89 (1.07%) | 4/0/2 | 0.344 | 7/1 | 5/1 |
| PPO pooled | S5 | 5 | 21/3/5 | 16 | C | 53.52 | 2880 (30.51%) | 21/3/4 | 0.742 | 19/1 | 16/0 |
| PPO pooled | X1 | 27 | 1/6/3 | 13 | – | 26.26 | 592 (6.42%) | 1/6/1 | 0.429 | 10/0 | 9/0 |
| PPO 0 | S1 | 9 | 0/0/1 | 0 | – | 0.33 | 0 (0.00%) | 0/0/1 | 0.325 | 0/0 | 0/0 |
| PPO 0 | S2 | 0 | 3/0/0 | 7 | CN | 64.86 | 1348 (56.05%) | 3/0/0 | 0.695 | 7/0 | 7/0 |
| PPO 0 | S3 | 9 | 0/0/1 | 0 | – | 3.24 | 1 (0.06%) | 0/0/1 | 0.312 | 0/0 | 0/0 |
| PPO 0 | S4 | 9 | 0/0/1 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.313 | 0/0 | 0/0 |
| PPO 0 | S5 | 0 | 6/1/0 | 3 | C | 47.63 | 484 (30.54%) | 6/1/0 | 0.732 | 3/0 | 3/0 |
| PPO 0 | X1 | 5 | 0/1/3 | 1 | – | 15.36 | 24 (1.49%) | 0/1/1 | 0.403 | 0/0 | 0/0 |
| PPO 1 | S1 | 9 | 0/0/0 | 1 | – | 0.72 | 0 (0.00%) | 0/0/0 | 0.321 | 0/0 | 0/0 |
| PPO 1 | S2 | 5 | 1/0/0 | 4 | – | 17.48 | 225 (10.93%) | 1/0/0 | 0.508 | 4/0 | 4/0 |
| PPO 1 | S3 | 7 | 0/0/0 | 3 | – | 3.64 | 0 (0.00%) | 0/0/0 | 0.330 | 0/0 | 1/2 |
| PPO 1 | S4 | 10 | 0/0/0 | 0 | – | 1.36 | 0 (0.00%) | 0/0/0 | 0.313 | 0/0 | 0/0 |
| PPO 1 | S5 | 2 | 1/1/3 | 3 | C | 48.38 | 700 (31.86%) | 1/1/3 | 0.685 | 5/1 | 3/0 |
| PPO 1 | X1 | 4 | 0/1/0 | 5 | N | 15.63 | 242 (10.48%) | 0/1/0 | 0.387 | 3/0 | 3/0 |
| PPO 2 | S1 | 9 | 1/0/0 | 0 | – | 1.29 | 10 (0.72%) | 1/0/0 | 0.322 | 1/0 | 0/0 |
| PPO 2 | S2 | 6 | 0/0/0 | 4 | – | 14.56 | 90 (3.68%) | 0/0/0 | 0.449 | 2/0 | 2/0 |
| PPO 2 | S3 | 3 | 1/0/6 | 0 | – | 23.70 | 3 (0.15%) | 1/0/6 | 0.396 | 0/2 | 0/0 |
| PPO 2 | S4 | 7 | 3/0/0 | 0 | – | 7.30 | 71 (5.40%) | 3/0/0 | 0.316 | 2/0 | 0/0 |
| PPO 2 | S5 | 2 | 3/0/2 | 3 | C | 48.69 | 584 (29.38%) | 3/0/1 | 0.697 | 3/0 | 3/0 |
| PPO 2 | X1 | 8 | 1/1/0 | 0 | – | 4.60 | 12 (0.89%) | 1/1/0 | 0.346 | 0/0 | 0/0 |
| PPO 3 | S1 | 9 | 0/0/1 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.324 | 0/0 | 0/0 |
| PPO 3 | S2 | 0 | 0/0/0 | 10 | CN | 17.50 | 364 (12.13%) | 0/0/0 | 0.490 | 2/0 | 2/0 |
| PPO 3 | S3 | 1 | 0/0/5 | 4 | C | 22.01 | 0 (0.00%) | 0/0/3 | 0.377 | 4/0 | 4/0 |
| PPO 3 | S4 | 6 | 0/0/0 | 4 | – | 26.75 | 13 (0.62%) | 0/0/0 | 0.405 | 5/0 | 4/0 |
| PPO 3 | S5 | 0 | 6/1/0 | 3 | C | 48.87 | 447 (27.37%) | 6/1/0 | 0.693 | 3/0 | 3/0 |
| PPO 3 | X1 | 4 | 0/2/0 | 4 | – | 44.11 | 203 (9.92%) | 0/2/0 | 0.487 | 3/0 | 3/0 |
| PPO 4 | S1 | 9 | 0/0/0 | 1 | – | 24.38 | 201 (11.51%) | 0/0/0 | 0.391 | 3/0 | 1/0 |
| PPO 4 | S2 | 7 | 0/0/0 | 3 | – | 55.55 | 355 (15.20%) | 0/0/0 | 0.637 | 5/0 | 3/0 |
| PPO 4 | S3 | 10 | 0/0/0 | 0 | – | 12.03 | 0 (0.00%) | 0/0/0 | 0.352 | 0/0 | 0/1 |
| PPO 4 | S4 | 5 | 1/0/2 | 2 | – | 13.01 | 5 (0.26%) | 1/0/2 | 0.346 | 0/1 | 1/1 |
| PPO 4 | S5 | 1 | 5/0/0 | 4 | C | 72.10 | 665 (32.66%) | 5/0/0 | 0.895 | 5/0 | 4/0 |
| PPO 4 | X1 | 6 | 0/1/0 | 3 | – | 44.49 | 111 (5.82%) | 0/1/0 | 0.496 | 4/0 | 3/0 |

### L02

| Policy | Family | Goals | Contact / zone / boundary | Timeouts | Flags | Intervention % | Fallback n (%) | Post-I C/Z/B | Layer ms | V −/+ | T +/− |
| --- | --- | ---: | --- | ---: | --- | ---: | ---: | --- | ---: | --- | --- |
| APF C04 | S1 | 5 | 0/0/0 | 5 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.317 | 0/0 | 0/0 |
| APF C04 | S2 | 10 | 0/0/0 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.406 | 0/0 | 0/0 |
| APF C04 | S3 | 3 | 7/0/0 | 0 | – | 17.54 | 165 (14.11%) | 7/0/0 | 0.409 | 0/0 | 0/0 |
| APF C04 | S4 | 10 | 0/0/0 | 0 | – | 0.70 | 0 (0.00%) | 0/0/0 | 0.325 | 0/0 | 0/0 |
| APF C04 | S5 | 2 | 4/0/0 | 4 | C | 3.03 | 46 (2.25%) | 4/0/0 | 0.465 | 0/2 | 0/0 |
| APF C04 | X1 | 4 | 0/0/0 | 6 | N | 0.00 | 0 (0.00%) | 0/0/0 | 0.324 | 0/0 | 0/0 |
| PPO pooled | S1 | 42 | 1/0/5 | 2 | – | 12.34 | 141 (1.68%) | 1/0/4 | 0.309 | 3/2 | 2/1 |
| PPO pooled | S2 | 15 | 2/0/0 | 33 | N | 41.16 | 1546 (11.69%) | 2/0/0 | 0.534 | 22/0 | 23/0 |
| PPO pooled | S3 | 26 | 1/0/12 | 11 | – | 20.36 | 32 (0.30%) | 1/0/10 | 0.338 | 7/5 | 9/3 |
| PPO pooled | S4 | 36 | 6/0/3 | 5 | – | 14.48 | 109 (1.33%) | 6/0/2 | 0.319 | 7/3 | 4/1 |
| PPO pooled | S5 | 4 | 14/3/4 | 25 | CN | 58.36 | 2019 (17.82%) | 14/3/4 | 0.733 | 27/1 | 25/0 |
| PPO pooled | X1 | 24 | 0/7/3 | 16 | – | 33.51 | 719 (7.11%) | 0/7/2 | 0.446 | 10/0 | 13/1 |
| PPO 0 | S1 | 9 | 0/0/1 | 0 | – | 0.53 | 0 (0.00%) | 0/0/1 | 0.260 | 0/0 | 0/0 |
| PPO 0 | S2 | 0 | 2/0/0 | 8 | CN | 72.05 | 1388 (52.22%) | 2/0/0 | 0.695 | 8/0 | 8/0 |
| PPO 0 | S3 | 8 | 0/0/0 | 2 | – | 5.21 | 0 (0.00%) | 0/0/0 | 0.279 | 1/0 | 2/0 |
| PPO 0 | S4 | 9 | 0/0/1 | 0 | – | 0.28 | 0 (0.00%) | 0/0/0 | 0.272 | 0/0 | 0/0 |
| PPO 0 | S5 | 0 | 5/1/0 | 4 | C | 44.98 | 417 (21.24%) | 5/1/0 | 0.656 | 4/0 | 4/0 |
| PPO 0 | X1 | 5 | 0/0/3 | 2 | – | 24.66 | 176 (9.87%) | 0/0/2 | 0.395 | 1/0 | 1/0 |
| PPO 1 | S1 | 10 | 0/0/0 | 0 | – | 4.00 | 4 (0.25%) | 0/0/0 | 0.271 | 0/0 | 0/1 |
| PPO 1 | S2 | 6 | 0/0/0 | 4 | – | 11.60 | 0 (0.00%) | 0/0/0 | 0.386 | 5/0 | 4/0 |
| PPO 1 | S3 | 8 | 0/0/0 | 2 | – | 4.96 | 9 (0.42%) | 0/0/0 | 0.279 | 0/0 | 1/3 |
| PPO 1 | S4 | 10 | 0/0/0 | 0 | – | 2.37 | 0 (0.00%) | 0/0/0 | 0.274 | 0/0 | 0/0 |
| PPO 1 | S5 | 2 | 3/1/2 | 2 | C | 41.73 | 328 (17.00%) | 3/1/2 | 0.649 | 4/1 | 2/0 |
| PPO 1 | X1 | 5 | 0/1/0 | 4 | – | 17.93 | 254 (11.02%) | 0/1/0 | 0.385 | 3/0 | 3/1 |
| PPO 2 | S1 | 9 | 1/0/0 | 0 | – | 4.14 | 42 (2.95%) | 1/0/0 | 0.277 | 1/0 | 0/0 |
| PPO 2 | S2 | 8 | 0/0/0 | 2 | – | 14.47 | 23 (0.94%) | 0/0/0 | 0.405 | 2/0 | 0/0 |
| PPO 2 | S3 | 0 | 1/0/9 | 0 | C | 33.95 | 23 (0.99%) | 1/0/9 | 0.390 | 0/5 | 0/0 |
| PPO 2 | S4 | 7 | 3/0/0 | 0 | – | 9.54 | 65 (4.84%) | 3/0/0 | 0.305 | 2/0 | 0/0 |
| PPO 2 | S5 | 1 | 1/0/2 | 6 | CN | 56.83 | 772 (30.03%) | 1/0/2 | 0.724 | 5/0 | 6/0 |
| PPO 2 | X1 | 5 | 0/2/0 | 3 | – | 32.26 | 100 (5.09%) | 0/2/0 | 0.402 | 0/0 | 3/0 |
| PPO 3 | S1 | 9 | 0/0/1 | 0 | – | 0.00 | 0 (0.00%) | 0/0/0 | 0.260 | 0/0 | 0/0 |
| PPO 3 | S2 | 0 | 0/0/0 | 10 | CN | 19.90 | 95 (3.17%) | 0/0/0 | 0.426 | 2/0 | 2/0 |
| PPO 3 | S3 | 1 | 0/0/3 | 6 | CN | 29.12 | 0 (0.00%) | 0/0/1 | 0.369 | 6/0 | 6/0 |
| PPO 3 | S4 | 6 | 0/0/0 | 4 | – | 27.75 | 14 (0.67%) | 0/0/0 | 0.362 | 5/0 | 4/0 |
| PPO 3 | S5 | 0 | 5/1/0 | 4 | C | 52.92 | 236 (12.18%) | 5/1/0 | 0.714 | 4/0 | 4/0 |
| PPO 3 | X1 | 4 | 0/3/0 | 3 | – | 38.75 | 26 (1.41%) | 0/3/0 | 0.502 | 2/0 | 2/0 |
| PPO 4 | S1 | 5 | 0/0/3 | 2 | – | 38.21 | 95 (4.02%) | 0/0/3 | 0.417 | 2/2 | 2/0 |
| PPO 4 | S2 | 1 | 0/0/0 | 9 | CN | 77.91 | 40 (1.34%) | 0/0/0 | 0.709 | 5/0 | 9/0 |
| PPO 4 | S3 | 9 | 0/0/0 | 1 | – | 23.95 | 0 (0.00%) | 0/0/0 | 0.356 | 0/0 | 0/0 |
| PPO 4 | S4 | 4 | 3/0/2 | 1 | – | 24.89 | 30 (1.70%) | 3/0/2 | 0.357 | 0/3 | 0/1 |
| PPO 4 | S5 | 1 | 0/0/0 | 9 | CN | 83.19 | 266 (9.07%) | 0/0/0 | 0.860 | 10/0 | 9/0 |
| PPO 4 | X1 | 5 | 0/1/0 | 4 | – | 53.58 | 163 (7.35%) | 0/1/0 | 0.541 | 4/0 | 4/0 |

## Overall matched changes

These totals include X1 and count every policy–layout case once, so the outcomes represent five PPO seeds and one APF policy. The registered ranking uses separate method weighting and excludes X1.

| Layer | Policy group | Goals off → on | Violations off → on | Timeouts off → on | Violations removed / added | Timeouts added / removed |
| --- | --- | --- | --- | --- | --- | --- |
| L00 | APF C04 | 36 → 34 | 9 → 11 | 15 → 15 | 0/2 | 0/0 |
| L00 | PPO pooled | 152 → 163 | 126 → 60 | 22 → 77 | 69/3 | 59/4 |
| L00 | All cases | 188 → 197 | 135 → 71 | 37 → 92 | 69/5 | 59/4 |
| L01 | APF C04 | 36 → 34 | 9 → 11 | 15 → 15 | 0/2 | 0/0 |
| L01 | PPO pooled | 152 → 162 | 126 → 66 | 22 → 72 | 64/4 | 54/4 |
| L01 | All cases | 188 → 196 | 135 → 77 | 37 → 87 | 64/6 | 54/4 |
| L02 | APF C04 | 36 → 34 | 9 → 11 | 15 → 15 | 0/2 | 0/0 |
| L02 | PPO pooled | 152 → 147 | 126 → 61 | 22 → 92 | 76/11 | 76/6 |
| L02 | All cases | 188 → 181 | 135 → 72 | 37 → 107 | 76/13 | 76/6 |

## Registered metrics and disposition

The rates below are the registered main-five, method-weighted means and ranges across the five paired layout blocks. Rate ranges are in percentage points. The eligible ranking is empty.

| Candidate | Violations %, mean / range | Strict success %, mean / range | Decision ms, mean / range |
| --- | --- | --- | --- |
| L00 | 21.20 / 9.00 | 57.20 / 18.00 | 53.322 / 0.508 |
| L01 | 22.20 / 8.00 | 57.00 / 18.00 | 51.108 / 1.716 |
| L02 | 21.20 / 8.00 | 54.60 / 21.00 | 47.430 / 0.735 |

The matched layer-off reference already flags **APF S1** (5/10 timeouts) and **PPO S5** (3/50 goals). It clears the gate in **APF S5** (4/10 goals, 4/10 timeouts) and **PPO S2** (16/50 goals, 10/50 timeouts). All three layer settings add those two failures. L02 also reaches the timeout threshold in PPO S5. On S2 the layer reduces pooled PPO violations from 24 to 5, 4 and 2, while increasing timeouts from 10 to 26, 28 and 33. On S5 each layer turns two APF goals into physical contacts. Across all PPO families, 55 of L00's 69, 51 of L01's 64, and 64 of L02's 76 removed violations become timeouts. These outcomes do not establish the cause of stalling or the probability of harm outside the simulator.

The protocol explicitly says **“Stop with no selection when no candidate is eligible.”** The scheduler took that branch. No tie or cycle was evaluated among eligible candidates because the set was empty. The study retains the null selection and leaves CONFIRMATION unopened. The original cap of **three configurations and 1,080 scored TUNING episodes** is exhausted, including 120 reused default sanity cases. The run recorded **215,117 simulator decisions** (L00 71,713, L01 69,066, L02 74,338). The detached sweep container ran for **27 min 55 s**, following the separate **3 min 43 s** sanity session. The historical 360-case layer-off reference adds no new tuning expenditure.

[Registered protocol](task14-7-safety-layer-protocol.md) · [Recorded sweep disposition](../results/task14-7-safety-sweep/phase.json) · [Run plan and policy-artifact provenance](../results/task14-7-safety-sweep/launch.json) · [Local audit and input digests](../results/task14-8-safety-closing/audit.json)

## Verification scope

The comparison is limited to ten TUNING layouts per family and the six frozen policies. Transition counts describe the saved runs. They provide no independent confirmation, broader or sealed-layout generalization, repeated timing benchmark, or formal safety proof. The registered confirmation/removal experiment was not run. The historical reference uses an earlier evaluator, so the expected layer compute cost is reported directly and cross-run latency differences are not attributed to the filter. The analysis used saved files and scheduled zero new simulation episodes for tuning or comparison.

After the report commit, the network-disabled regression suite passed **287 unit and benchmark tests**, three live Gymnasium/SB3/VecEnv checks, two live Transport integration cases and **15 Gazebo regressions** in **90 seconds**. Five sealed-layout tests and four tests that require a CartPole training fixture were skipped. Only the main development container remained running. [Regression log](../results/task14-8-safety-closing/tests.log)
