# Task 13.18 altitude margin analysis and probe forensics

## Audit of the Task 13.17 gate

The four original 100k evaluations each scored 50 TUNING layouts. The gate combines an absolute floor of 25 strict successes, a per-seed historical success floor, and a per-seed maximum for the sum of physical contacts, zone endings and boundary endings. Timeouts are reported separately.

| Family | Seed | Strict successes | Required | Violations | Max allowed | Timeouts | Lower boundary | Failed gate component |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| S2 | 0 | 18 | 25 | 30 | 39 | 2 | 30 | Absolute success floor |
| S2 | 1 | 29 | 33 | 21 | 17 | 0 | 21 | Historical success floor and violation ceiling |
| S5 | 0 | 6 | 25 | 28 | 45 | 16 | 0 | Absolute success floor |
| S5 | 1 | 14 | 25 | 36 | 49 | 0 | 1 | Absolute success floor |

S2 seed 1 passed the 25/50 floor. It fell four successes short of the historical floor and exceeded the violation limit by four. All 21 violations were lower-altitude boundary endings. The saved scheduler and attempt logs show that this replica resumed at 60,000 decisions. Neither that interruption nor infrastructure faults counted toward the scored gate. Only S5 seed 0 met the collapse criterion of at most 20% strict success. None of the four replicas reached the timeout-only non-solving threshold. The new experiments in this report are offline replay and reference checks. [Task 13.17 protocol](task13-17-probe-protocol.md)

## Deterministic checkpoint replay

The offline replay used each of the four final 100k v2 checkpoints, its matching frozen normalizer, and layouts 200000–200049. Checkpoint hashes were checked against the manifest and final validation row. All **200 replay outcomes matched** the original episode outcome on the same layout. Replay wall time was 347.05 s. The measured starting altitude was **0.4543955 m** for all four groups. Altitude minima were sampled from the 4 ms physics ledger and clipped at the interpolated terminal event. Times in this section start at the hover-ready boundary.

| Family | Seed | Per-episode minimum altitude, min / median / max (m) | Lower endings | Lower ending time, min / median / max (s) | Earliest layout |
| --- | ---: | --- | ---: | --- | ---: |
| S2 | 0 | 0.370 / 0.370 / 0.422 | 30 | 6.674 / 20.514 / 29.029 | 200029 |
| S2 | 1 | 0.370 / 0.416 / 0.454 | 21 | 2.903 / 19.215 / 21.198 | 200030 |
| S5 | 0 | 0.429 / 0.454 / 0.454 | 0 | Unavailable | — |
| S5 | 1 | 0.370 / 0.454 / 0.454 | 1 | 19.389 / 19.389 / 19.389 | 200039 |

A downward command was an applied vertical velocity below −0.005 m/s. A sustained onset required three consecutive such 100 ms commands. All **52 lower-boundary episodes** contained sustained downward commands. Every S2 seed-0 ending had a downward command in the preceding second but an *upward* terminal command. The latest downward decision ended between 0.053 and 0.588 s before those crossings (median 0.324 s). For S2 seed 1, 20 of 21 had a downward command in the preceding second. Its terminal commands were 11 downward, seven upward and three within ±0.005 m/s. The sole S5 lower ending had a downward terminal command of −0.0326 m/s. Terminal commands describe the action already issued for that physics interval. They do not demonstrate why the vehicle crossed the boundary.

For S2, local alignment required the model center to be inside the opening's Y interval trimmed by the 0.37 m body radius and within 1.0 m of the wall-center X plane. State at the beginning of a command was used to assess alignment during descent. Zero lower-ending episodes in either seed began their first sustained descent in that aligned region. However, downward commands later overlapped local alignment in **30/30** seed-0 lower endings and **10/21** seed-1 lower endings. At the event, **27/30** and **17/21** respectively were laterally in the safe-width Y band, irrespective of X. The same local overlap occurred in all 18 successful seed-0 episodes and all 29 successful seed-1 episodes. That overlap is common during traversal and does not isolate the cause of lower-boundary endings.

## S5 terminal and dwell evidence

| Seed | Static obstacle | Moving box | Restricted zone | X upper boundary | Z lower boundary | Timeout | Strict goal |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 4 | 7 | 16 | 1 | 0 | 16 | 6 |
| 1 | 4 | 13 | 5 | 13 | 1 | 0 | 14 |

Zone vicinity means the detector-expanded signed distance was between 0 and 0.15 m, or a zone-entry event was recorded. A directional approach proxy requires three successive decision observations in that band, each with declining clearance by more than 0.0001 m and applied normalized motion projected toward the zone center of at least 0.10. Seed 0 met the proxy in all 16 zone endings, four goals and four timeouts. Seed 1 met it in all five zone endings, two goals and two physical contacts. These measurements establish an approach pattern. Policy intent is unverified.

Across seed 0's **16 timeouts**, the mean position during the final ten seconds of every episode lay beyond the goal in +X, on its −Y side, and above target altitude. Median mean offsets were **+0.594 m X**, **−0.362 m Y** and **+0.227 m Z**. The median mean distance to goal was **0.805 m**, with episode means ranging **0.604–1.140 m**, outside the 0.30 m goal radius on average. Median maximum horizontal excursion from each episode's dwell center was **0.659 m**. The zone was the closest mean hazard in those windows, with zero samples in its defined vicinity. The four earlier zone approaches occurred before these dwell windows. Dwell positions and nearest-hazard distances are descriptive. They do not distinguish intentional orbiting from missed goal capture, oscillation, or a different policy failure.

[Per-episode terminal IDs, altitude and dwell evidence](../results/task13-18-altitude/probe-episodes.csv) · [Replay summary](../results/task13-18-altitude/probe-summary.json)

## Altitude options and goal convention

The existing X3 materializes on the ground with model-origin Z **0.075 m**. The layout's nominal cruise start and goal are both **0.45 m** today. The current velocity warmup commands a 0.10 m/s ascent for 4.0 simulated seconds, then zero vertical rate for 2.6 s, before observations are scored. The lower model-origin boundary with the 0.37 m proxy radius is **0.37 m**.

The offline sandbox varied only the initial ascent command while retaining the 4.0 s climb interval, 2.6 s settling interval, 4 ms timestep, the ground spawn and the same absolute mover clock. It did not use `set_pose`. The published warmup rates are reset-time controller commands. The existing live startup guard rejects a hover above 0.70 m. The probe harness widened that guard locally to admit the 0.75 m candidate, then applied its own stricter target-specific settlement checks. The production guard remains unchanged. For each experimental altitude it paired nominal start and goal Z and raised only the Z component of the reference waypoints. Scene objects, layout IDs, horizontal placements, mover paths and terminations were retained. The oracle used the Task 13.7 altitude-hold witness and the straight probe used its original fixed horizontal command. The two probes used independent disposable servers.

Warmup acceptance required final altitude within 0.020 m of target, final vertical speed magnitude no more than 0.015 m/s, at most 0.009 m altitude span in the final 0.6 s, and no violation of the altitude or speed criteria after 2.0 s of settling. The table reports the last observed out-of-band tick after the zero-rate command, giving a 4 ms transition resolution. Geometric route checks used the existing 0.37 m volume expansion and the scheduled direct-route mover check. A physical overflight by that convention requires model-center altitude above 1.22 m for the 0.85 m mover and above 1.67 m for a 1.30 m obstacle. All four nominal cruise levels are below both thresholds.

For a future altitude-only comparison, set the goal center to the corresponding nominal cruise altitude while retaining the **0.30 m 3D goal radius**. Keeping the goal at 0.45 m while cruising at 0.55, 0.65 or 0.75 m would reduce the horizontal cross-section of that goal sphere to about 0.283, 0.224 or 0 m respectively. A fixed 0.45 m goal with an explicit descent requirement is a separate experiment.
## Warmup and route results

The reference sweep scored **2,400 episodes** on TUNING layouts 200000–200049. Each altitude had 50 straight and 50 oracle episodes per family, including X1. No scored episode was discarded. A separate eight-case warmup pilot is excluded. The first harness invocation stopped on an indentation error before opening a simulator. The corrected invocation furnished the warmup pilot.

| Nominal start and goal (m) | Warmup vertical command (m/s) | Achieved altitude (m) | Margin above lower boundary (m) | Settling after the zero-rate command (s) | Warmup passes |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.45 | 0.100 | 0.454395 | 0.084395 | 1.056 | 600/600 |
| 0.55 | 0.124 | 0.547815 | 0.177815 | 1.172 | 600/600 |
| 0.65 | 0.149 | 0.646025 | 0.276025 | 1.272 | 600/600 |
| 0.75 | 0.174 | 0.744236 | 0.374236 | 1.356 | 600/600 |

The smallest measured proxy-expanded obstacle clearance after lift-off was 1.219 m. The full sweep logged 4 startup retries. The nominal route had 0 changed hazard-identity sets versus 0.45 m across family, layout and altitude pairs.

Every table cell below is **straight failures out of 50 (rate) / oracle strict successes out of 50**. The strict straight failure bands are 40–70%, except 60–90% for S3. The historical oracle target is at least 90%. Every individual layout kept the same outcome category across all four heights for each reference.

| Family | 0.45 m | 0.55 m | 0.65 m | 0.75 m | Nominal direct-route hazard counts at 0.45 m |
| --- | --- | --- | --- | --- | --- |
| s1_static | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30/50 layouts · static_obstacle 30 |
| s2_narrow_passage | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30/50 layouts · wall_lower 12, wall_upper 18 |
| s3_encounter | 35 (70%) / 50 | 35 (70%) / 50 | 35 (70%) / 50 | 35 (70%) / 50 | 35/50 layouts · moving_box 35 |
| s4_side_crossing | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30/50 layouts · moving_box 30 |
| s5_multiple_threat | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30/50 layouts · moving_box 8, restricted_zone 13, static_obstacle 9 |
| x1_restricted_zone | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30 (60%) / 50 | 30/50 layouts · restricted_zone 30 |

Static and zone intersections use the inflated volume along the nominal segment. Moving-object counts come from its scheduled relative trajectory. They are geometric and timing proxies. Actual straight or oracle terminal identities are reported separately in the reference results. Volumes remain present even on layouts where the direct segment has no intersection.

The original reference runner was stopped after preserving 489 completed episode rows. To shorten the sweep, the remaining straight episodes used a constant command and batched paused steps. Before switching, 24 independent paired replays at layout 200001, covering all six families and four heights, matched the standard 25-tick implementation exactly on every scored physics tick, terminal nanosecond, terminal identity and settled altitude. Every remaining oracle episode still used the original 25-tick steering loop. The canonical 2,400 rows contain no duplicate family, altitude, layout or reference mode.

[Altitude reference summary](../results/task13-18-altitude/reference-summary.json) · [Batched straight parity check](../results/task13-18-altitude/batch-proof-check.txt)

## Recommendation and cheapest next probe

Recommend **0.55 m nominal start and 0.55 m goal** for the next controlled comparison. It is the lowest raised option that preserved the measured warmup, direct-route geometry, straight failure bands and oracle target. Its measured lower-altitude margin was about 0.178 m, compared with 0.084 m today. The evidence supports testing the hypothesis that added margin reduces S2 boundary endings. It does not support a prediction that raising altitude will cure S5's goal-capture or mixed-threat failures.

The cheapest next check is a deterministic **zero-training** replay of the same four frozen Task 13.17 checkpoints on the same 50 S2 and S5 TUNING layouts, with only the recommended paired start and goal altitude changed. The current 200-episode replay took 347 s. Predeclare the Task 13.17 gate unchanged: at least 25/50 strict successes per seed and family, at least its historical strict-success floor, and total violations no higher than its historical ceiling. Retain the original collapse and non_solving flags, per-type terminal counts and lower-boundary timings. If seeds disagree, report each and wait for the owner's decision. A replay at a shifted input distribution is an inference diagnostic. A change in strict outcomes under a paired start and goal shift cannot by itself separate added headroom from the effect of moving the goal. If a separately approved learning probe is needed, keep the same two seeds, four fresh 100k runs, frozen C2 settings and the same gate.

An adopted altitude change creates **environment v3**. It can keep the existing 42-value observation v2 contract. Document the warmup, goal convention, mover time reference, frozen configuration, detector margins and separate versioned seed manifests before evaluating it. A changed physical start or goal changes the conditions defined by the sealed layouts. Keep the existing sealed artifacts for v2 and keep any future v3 held-back layouts unscored until the v3 protocol is frozen. APF must receive the same v3 scene, reset physics, start and goal, observations, timing and action limits. No candidate has been adopted.

## Verification boundary

The scoped full suite passed 263 unit and benchmark tests, both offline Gazebo Transport integrations and all 15 Gazebo regression checks. Five sealed-layout checks and four tests with a training fixture were explicitly skipped. No training, APF, CONFIRMATION layouts or sealed test layouts were used. No production simulator code, assets, previous experiment artifacts or difficulty manifests were edited.

Unverified items include policy performance at the raised altitudes, whether altitude margin changes explain the S2 failures, policy intent in S5, learning or adaptation at a new altitude, behavior on unseen layouts, and real-world safety. The tested reference altitude bands do not certify learnability or physical flight fidelity.

The diagnostic harness and raw JSONL remain in the local ignored evidence directory. The CSV gives the terminal and dwell rows, and the raw probe JSONL retains time-aligned positions, commands and altitude records at decision boundaries.

[Scoped full-suite log](../results/task13-18-altitude/tests.log)
