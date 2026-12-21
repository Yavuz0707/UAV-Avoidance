# Task 13.15 S2 and S5 collapse diagnosis

- **S2.** The five stage-final checkpoints scored **11 / 33 / 4 / 0 / 16** strict successes out of 50 each. Straight scored **20/50** and the Task 13.7 witness scored **50/50**.
- **S5.** The five stage-final checkpoints scored **3 / 0 / 1 / 0 / 9** strict successes out of 50 each. Straight scored **20/50** and the Task 13.7 witness scored **50/50**.

The offline run scored 500 checkpoint episodes, 500 zone-probe episodes, and 200 matched reference episodes in 1356.2 s. It recorded one non-scored startup retry and zero discarded simulator failures. A separate eight-episode pilot is excluded. The first 20 strict outcomes reproduce Task 13.14 for all ten checkpoints.

The retry was for S5 layout 200045, mode `ignore-zone`, checkpoint seed 4. Gazebo raised `ReadTimeoutError: No qualifying X3 statistics before the deadline` before the first action. The same layout started successfully on the bounded retry and produced an outcome. The journal contains two records for this single incident.

[Task 13.14 checkpoint manifest](../results/task13-14-closing/completed-stages.json) · [Task 13.7 witness](task13-7-difficulty-calibration.md) · [Per-episode evidence](../results/task13-15-diagnosis/episode-index.csv) · [Full-precision summary](../results/task13-15-diagnosis/summary.json)

## Scope and method

The primary models are each family's own five final 100,000-decision checkpoints. S2 uses the S2 stage endpoint and S5 uses the S5 stage endpoint, including the canonical S5 seed 1 rerun. This matches the S2 and S5 numbers in the Task 13.14 per-family table. S2 retention after S5 and the prior S4 retention result were outside this diagnostic. Each model was loaded on CPU with its matching, frozen VecNormalize statistics. The saved model and normalization hashes were checked against the Task 13.14 manifest before use.

The paired design uses the same 50 validation layouts, 200000–200049, for each trained seed and each reference. A separate disposable Gazebo server starts from the same paused, hover-ready boundary for each case. The main run uses eight workers in the existing network-disabled image. Physics remains at 4 ms with 25 ticks per decision. The policy action is deterministic and uses the frozen action mapping, including 0.25 vertical scale. No action filter is installed. The Task 13.7 altitude-hold witness and its fixed-heading straight reference use their original command functions with the existing paused-session transport. The witness has the generated route and different command authority, so its results indicate fixture feasibility under these reference conditions.

For the zone probe, a diagnostic-only wrapper removes zone candidates from the terminal detector and records every distinct zone's first entry separately. The policy still sees zone geometry. Physical collisions, flight boundaries and timeouts still stop episodes. A goal after a zone entry counts as a permissive arrival. Strict success requires no observed zone entry. S2 has no zones and therefore provides a negative control for the intervention. No learned parameters or deployment settings change.

Positions and altitude at the event are taken from the closing physics tick for contacts and interpolated across the tick for geometric events. Event distance is reported as both cumulative path length and remaining 3D distance to the goal. Minimum goal distance uses the existing piecewise-linear diagnostic through the terminal event. The measured S2 approach threshold is 0.60 m of horizontal gap-center distance. The S5 approach threshold is 0.15 m from the body-expanded zone boundary or an actual entry. These descriptive cutoffs do not establish successful traversal. The first reference deviation is the first recorded decision or terminal point with over 0.30 m of 3D separation at the same elapsed simulation time, with the reference interpolated between decision samples. The nominal sampling interval is 0.1 s, so short deviations between observations can be missed. Comparison ends at the first trajectory ending. A same-time position difference can also reflect different speed along a common path.

## Observation interpretation

The 36-value observation is a nine-value ego/goal block and three nine-value threat records. Each record contains surface offset XYZ in metres, relative velocity XYZ in m/s, closest-approach time in seconds, adjusted clearance in metres, and a presence flag. Threats are sorted by absolute clearance. Record position can change as the drone moves. The observation contains neither identifiers nor complete extents. In S2, wall-side offsets can provide a local cue when both nearest points land on the facing inner edges. Geometry can remain ambiguous in other poses even when both walls are present. In S5, static objects have zero velocity in the world frame. Their relative velocities are the same negative ego velocity, and both equal zero when the ego velocity is zero.

## Strict outcomes and matched references

All denominators in this table are 50 scored layouts. Seed-to-seed spread remains visible.

| Family | Policy | Seed | Strict successes | Wall lower | Wall upper | Static | Mover | Other contact | Zone | Boundary | Timeout | Approached |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S2 | Task 13.7 witness | — | 50 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 50 |
| S2 | Straight | — | 20 | 12 | 18 | 0 | 0 | 0 | 0 | 0 | 0 | 20 |
| S2 | PPO | 0 | 11 | 15 | 18 | 0 | 0 | 0 | 0 | 6 | 0 | 19 |
| S2 | PPO | 1 | 33 | 12 | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 38 |
| S2 | PPO | 2 | 4 | 0 | 38 | 0 | 0 | 0 | 0 | 8 | 0 | 14 |
| S2 | PPO | 3 | 0 | 10 | 17 | 0 | 0 | 0 | 0 | 21 | 2 | 10 |
| S2 | PPO | 4 | 16 | 10 | 0 | 0 | 0 | 0 | 0 | 22 | 2 | 18 |
| S5 | Task 13.7 witness | — | 50 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| S5 | Straight | — | 20 | 0 | 0 | 9 | 8 | 0 | 13 | 0 | 0 | 13 |
| S5 | PPO | 0 | 3 | 0 | 0 | 31 | 9 | 0 | 4 | 1 | 2 | 6 |
| S5 | PPO | 1 | 0 | 0 | 0 | 9 | 21 | 0 | 14 | 5 | 1 | 22 |
| S5 | PPO | 2 | 1 | 0 | 0 | 9 | 22 | 0 | 10 | 8 | 0 | 16 |
| S5 | PPO | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 50 | 0 | 0 |
| S5 | PPO | 4 | 9 | 0 | 0 | 17 | 7 | 0 | 14 | 2 | 1 | 16 |

- **S2.** PPO reached the goal in 64/250 paired episodes (seed range 0–33/50), versus straight 20/50 and the witness 50/50. Compared with straight on the same seed-layout pairs, PPO alone succeeded 35 times, straight alone succeeded 71 times, and 144 pairs had the same success status. First witness deviation was visible in 250/250 episodes, with a median of 1.60 s among detected deviations. Failure shares by terminal identity were `wall_upper` 73/186 (39.2%), `z_min` 59/186 (31.7%), `wall_lower` 47/186 (25.3%), `time_limit` 4/186 (2.2%), `y_max` 3/186 (1.6%).
- **S5.** PPO reached the goal in 13/250 paired episodes (seed range 0–9/50), versus straight 20/50 and the witness 50/50. Compared with straight on the same seed-layout pairs, PPO alone succeeded 3 times, straight alone succeeded 90 times, and 157 pairs had the same success status. First witness deviation was visible in 242/250 episodes, with a median of 1.30 s among detected deviations. Failure shares by terminal identity were `static_obstacle` 66/237 (27.8%), `z_min` 65/237 (27.4%), `moving_box` 59/237 (24.9%), `restricted_zone` 42/237 (17.7%), `time_limit` 4/237 (1.7%), `y_max` 1/237 (0.4%).

## Zone-probe and vertical-action results

| Family | Seed | Strict base | Zone-ending base | Permissive goals | Strict probe | Probe entries | Max altitude (m) | Above physical footprint | Mean absolute applied X / Y / Z |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| S2 | 0 | 11 | 0 | 11 | 11 | 0 | 1.142 | 0 | 0.899 / 0.611 / 0.195 |
| S2 | 1 | 33 | 0 | 33 | 33 | 0 | 0.739 | 0 | 0.957 / 0.501 / 0.084 |
| S2 | 2 | 4 | 0 | 4 | 4 | 0 | 0.545 | 0 | 0.949 / 0.678 / 0.147 |
| S2 | 3 | 0 | 0 | 0 | 0 | 0 | 0.510 | 0 | 0.913 / 0.788 / 0.050 |
| S2 | 4 | 16 | 0 | 16 | 16 | 0 | 0.617 | 0 | 0.968 / 0.493 / 0.045 |
| S5 | 0 | 3 | 4 | 4 | 3 | 4 | 0.938 | 0 | 0.801 / 0.549 / 0.152 |
| S5 | 1 | 0 | 14 | 0 | 0 | 14 | 0.704 | 0 | 0.868 / 0.582 / 0.088 |
| S5 | 2 | 1 | 10 | 1 | 1 | 10 | 0.523 | 0 | 0.928 / 0.616 / 0.123 |
| S5 | 3 | 0 | 0 | 0 | 0 | 0 | 0.455 | 0 | 0.795 / 0.569 / 0.081 |
| S5 | 4 | 9 | 14 | 11 | 9 | 14 | 0.474 | 0 | 0.869 / 0.526 / 0.106 |

- **S2 negative control.** 0 of 250 pairs changed terminal category. The maximum same-time pose separation across the paired common prefixes was 0 m.
- **S5 zone continuations.** 21 to `flight_boundary`, 3 to `goal`, 2 to `physical_collision`, 16 to `timeout`. The maximum same-time pose separation across the paired common prefixes was 0 m.
- **S2 PPO.** Applied Z was at least +0.02 in 14573/27443 decisions (53.1%) and at most −0.02 in 7936/27443 (28.9%). Maximum altitude 1.142 m. 0/250 episodes had a physics sample over a physical footprint with body-radius clearance above its top.
- **S2 zone probe.** Applied Z was at least +0.02 in 14573/27443 decisions (53.1%) and at most −0.02 in 7936/27443 (28.9%). Maximum altitude 1.142 m. 0/250 episodes had a physics sample over a physical footprint with body-radius clearance above its top.
- **S5 PPO.** Applied Z was at least +0.02 in 11718/21252 decisions (55.1%) and at most −0.02 in 6859/21252 (32.3%). Maximum altitude 0.938 m. 0/250 episodes had a physics sample over a physical footprint with body-radius clearance above its top.
- **S5 zone probe.** Applied Z was at least +0.02 in 14274/27313 decisions (52.3%) and at most −0.02 in 8907/27313 (32.6%). Maximum altitude 0.938 m. 0/250 episodes had a physics sample over a physical footprint with body-radius clearance above its top.

## S2 observation samples

These are the actual seed-0 policy observations at hover and at 3.0 seconds on the first five TUNING layouts. The two occupied slots are printed in policy order. The third record is nine zeros in each sample. Scalars are rounded to three decimals here. The companion JSON retains full precision.

| Layout | Time (s) | Gap center (x, y), width (m) | Threat record 1 | Threat record 2 |
| --- | ---: | --- | --- | --- |
| 200000 | 0.0 | 0.368, -1.620, 1.745 | `[3.307, 0.000, 0.000, 0.000, 0.000, -0.001, 0.000, 2.787, 1.000]` | `[3.307, -2.557, 0.000, 0.000, 0.000, -0.001, 0.000, 3.661, 1.000]` |
| 200000 | 3.0 | 0.368, -1.620, 1.745 | `[2.189, 0.000, 0.000, -0.460, -0.039, -0.120, 4.429, 0.061, 1.000]` | `[2.189, -2.970, 0.000, -0.460, -0.039, -0.120, 3.922, 2.661, 1.000]` |
| 200001 | 0.0 | -0.185, 1.428, 1.624 | `[2.774, 0.000, 0.000, 0.000, 0.000, -0.001, 0.000, 2.254, 1.000]` | `[2.774, 2.490, 0.000, 0.000, 0.000, -0.001, 0.000, 3.207, 1.000]` |
| 200001 | 3.0 | -0.185, 1.428, 1.624 | `[1.658, 0.000, 0.000, -0.460, -0.214, -0.056, 2.931, 0.198, 1.000]` | `[1.658, 3.200, 0.000, -0.460, -0.214, -0.056, 5.557, 1.706, 1.000]` |
| 200002 | 0.0 | 0.137, -1.574, 1.838 | `[3.275, 0.000, 0.000, 0.000, 0.000, -0.001, 0.000, 2.755, 1.000]` | `[3.275, -2.383, 0.000, 0.000, 0.000, -0.001, 0.000, 3.531, 1.000]` |
| 200002 | 3.0 | 0.137, -1.574, 1.838 | `[2.158, 0.000, 0.000, -0.459, -0.059, -0.121, 4.327, 0.085, 1.000]` | `[2.158, -2.863, 0.000, -0.459, -0.059, -0.121, 3.590, 2.626, 1.000]` |
| 200003 | 0.0 | 0.181, 2.035, 1.603 | `[3.351, 0.000, 0.000, 0.000, 0.000, -0.001, 0.000, 2.831, 1.000]` | `[3.351, 2.602, 0.000, 0.000, 0.000, -0.001, 0.000, 3.722, 1.000]` |
| 200003 | 3.0 | 0.181, 2.035, 1.603 | `[2.231, 0.000, 0.000, -0.461, 0.175, 0.083, 4.114, 0.344, 1.000]` | `[2.231, 3.597, 0.000, -0.461, 0.175, 0.083, 1.594, 3.637, 1.000]` |
| 200004 | 0.0 | 0.189, -1.776, 1.668 | `[3.239, 0.000, 0.000, 0.000, 0.000, -0.001, 0.000, 2.719, 1.000]` | `[3.239, -2.594, 0.000, 0.000, 0.000, -0.001, 0.000, 3.630, 1.000]` |
| 200004 | 3.0 | 0.189, -1.776, 1.668 | `[2.122, 0.000, 0.000, -0.459, -0.052, -0.120, 4.269, 0.063, 1.000]` | `[2.122, -3.069, 0.000, -0.459, -0.052, -0.120, 3.566, 2.799, 1.000]` |


## What the diagnostics establish

- **S2 geometry.** A synthetic alteration of layout 200000 moved the gap center by +0.025 m and changed its width from 1.7445 to 1.7945 m while preserving every float32 observation value at the same pose. The current observation lacks information that would uniquely determine gap center and width at every pose. It still exposes local surface cues and does not establish that S2 is unsolvable from observations across time.
- **S5 semantics.** Swapping identical stationary cylinder geometry between a solid and a virtual zone produced exactly equal 36-value tensors. The shared record was `[4.3143, -1.43084, 0, 0, 0, 0, 0, 4.02538, 1]`. Thus hard-contact versus zone semantics are missing for this matched input. A learned policy could use scene correlations or avoid both categories, while the individual records would still be identical.
- **S5 zone-only continuation.** 3/42 baseline zone endings reached the goal when zone termination was suppressed. These are permissive arrivals only. Physical contacts, boundaries and timeouts remain genuine limitations under the original checkpoint, so zone termination alone does not explain the collapse.

The episode index stores exact collision model names and sphere/zone or flight-boundary identifiers. `wall_lower` and `wall_upper` are the lower-Y and upper-Y passage walls. `z_min` is a flight-boundary event. The same-time position columns locate the first measured reference divergence.

- **S2, seed 0, layout 200000.** Separation first exceeded 0.30 m after 1.300 s. The policy was at (-2.83, 0.19, 0.54) m and the witness at (-2.87, -0.13, 0.44) m. The policy ended at `wall_upper` after 7.240 s, with altitude 1.111 m and minimum goal distance 3.461 m.
- **S5, seed 0, layout 200000.** Separation first exceeded 0.30 m after 1.000 s. The policy was at (-3.23, 0.09, 0.49) m and the witness at (-3.28, 0.44, 0.44) m. The policy ended at `static_obstacle` after 5.172 s, with altitude 0.795 m and minimum goal distance 4.786 m.

The moving box top is 0.85 m, and the fixed-obstacle and S2 wall tops are 1.30 m. The clearance diagnostic requires the model origin to exceed the relevant top by the 0.37 m body radius while overlapping the body-expanded horizontal footprint.

## Candidate fixes, hypotheses and costs

| Candidate | Hypothesis it would test | Relative cost |
| --- | --- | --- |
| Versioned observations with explicit gap geometry, extents and threat category | The current observation aliases layouts or event semantics often enough to limit learning. Compare with the original observation under equal training and evaluation budgets. | Full retraining from compatible initial models. Repeating five S1 initializations and the five-seed S2–S5 chain at the prior budgets would use about 2.75M decisions, roughly 12–14 training hours at the prior throughput before evaluations. |
| Longer stage budget with the original observation and reward | Fixed-budget optimization is under-converged. Test whether lengthening a stage improves its own strict outcomes and earlier-family retention. | Another 100k per seed costs 500k decisions for one stage, roughly 2.1–2.5 training hours before evaluations at the prior throughput. |
| Reward ablation with the same observation and budget | The current incentives favor early straight-line progress or termination over safe progress through a gap or around interacting obstacles. | Five matched 100k stage runs per ablation cost 500k decisions. Compare terminal causes and strict outcomes as well as returns. |
| Curriculum ablation that varies spacing or task composition gradually | Abrupt changes in task composition produce an optimization problem or earlier-family forgetting. | At least the affected stage budget with the same five seeds. An S2–S5 comparison at the same decision budget would use 2M decisions. |

These are hypotheses and budget estimates. None of the changes was implemented or evaluated here.

## Verification boundaries

The reference comparison is paired by layout and describes only these saved models and these 50 TUNING layouts. Reusing each layout across all five seeds does not yield 250 independent scenarios. The witness has information unavailable in the policy tensor and uses its own altitude-hold rule. The straight controller uses a fixed initial heading. Both are descriptive local baselines. The zone probe isolates continuation after zone termination under the unchanged checkpoint. It cannot establish whether reward, observation, curriculum or training budget caused the original behavior. An altitude sample above a footprint is geometric evidence at a physics tick. It does not establish a complete traversal, which motor commands caused the clearance, or physical fidelity. Body-radius padding gives a conservative above-top test. Neither unseen-layout generalization nor real-world behavior was verified.

## Verification and reproduction

The corrected suite ran 157 core unit tests (152 passed, five sealed-layout cases skipped), 106 benchmark tests (102 passed, four checkpoint-training cases skipped), two offline Gazebo Transport integrations and 15 offline Gazebo regressions. The corrected run took 34 s. The initial test runner skipped the four checkpoint tests at method level, which still invoked their temporary educational CartPole class fixture requesting nine timesteps. That fixture expects 16 actual rollout steps, which the redirected log did not independently report. The corrected run skipped the entire class and used a guard that would fail if its setup were invoked. No UAV training occurred. The synthetic observation counterexamples and both sets of saved-policy episodes used inference only.

The source checkout was `5f759d0fa3f4407ff7576f9f8abe953739c5739f` mounted read-only. The CPU image ID was `17fdd8ed9a115acc5d26238387f737371d08dc78c836ed6933a4550ee8f010b8`. The diagnostics did not load any CONFIRMATION or sealed test layouts. They used no APF and no action filter. Production code, the controller, physics settings, Docker configuration and previous experiment artifacts were left in place.

Commands used from the repository root in WSL. The evidence directory retains the diagnostic-only helpers, raw path rows and logs locally. The runner opens its episode output exclusively and requires a fresh evidence destination for a repeat.

```bash
out=results/task13-15-diagnosis
bash "$out/run.sh"
python3 "$out/summarize.py"
python3 "$out/audit-evidence.py"
python3 "$out/report-sections.py"
```

The raw episode JSONL SHA-256 was `d389fb9af2deb68241ce3870a4cc299cdc39b3c9f52186a2581cbe9571161885`.

[Corrected test log](../results/task13-15-diagnosis/tests-no-training.log) · [Evidence integrity check](../results/task13-15-diagnosis/evidence-check.log) · [Synthetic observation counterexamples](../results/task13-15-diagnosis/synthetic.json)
