# Task 14.7 shared runtime safety layer protocol

This protocol precedes the default sanity run and the shared tuning sweep. All layer settings and methodological choices below are advisor-unconfirmed. The scope is the frozen civilian X3 simulation. The layer is an experimental runtime controller. The study provides no formal safety guarantee or real-aircraft validation.

## Runtime contract

Run environment v3 and observation v2 with the frozen 0.55 m start and goal, 4 ms physics ticks, 100 ms policy decisions, 0.25 vertical scale and 0.5 slew. The filter takes the raw 42-value observation and proposed normalized three-axis command. The exact same filter code and parameters handle C04's raw-input APF proposal and PPO's proposal made using its saved observation normalization. The layer has no access to layout objects, exact signed geometry, future mover commands or oracle paths. S2 gap cues remain available to the policies. Layer prediction uses the three present threat surfaces and their aligned zone flags. Use the published S5 final model and paired VecNormalize statistics for each of training seeds 0–4 on S1–S5, and the corresponding final X1 branch models and statistics on X1. Freeze statistics and use deterministic inference throughout.

The model holds current measured velocity for a 0.22 s response delay. A first-order response with a 0.40 s time constant then approaches 0.46 m/s at a full horizontal command and 0.115 m/s at a full vertical command. The vertical gain extrapolates from the measured horizontal response and frozen scale. With elapsed time \(t\), \(u=\max(0,t-0.22)\), observed velocity \(v_0\) and target velocity \(v_*\), displacement is \(v_0t+(v_*-v_0)[u-0.40(1-e^{-u/0.40})]\). For each threat, reconstruct its constant world velocity from the observed relative velocity plus ego velocity. Advance its reported nearest-surface point under that velocity and subtract the forecast ego displacement. Use closest approach along segments between samples spaced at most 100 ms, with clearance equal to point distance less the 0.37 m body proxy radius and the registered margin. Zones use the same margin around their nearest observed surface as a proxy for the volume. Check altitude against the observed center bounds of 0.37 and 2.63 m, with an inward margin. If a forecast starts in a soft margin, it must stay outside the hard bound, never worsen its clearance and end farther out to count as recovery.

Pass through the proposal when no hazard is predicted. Try shrinking it to 50% then 25%, horizontal turns of ±45° then ±90° ordered by better goal alignment, then adding full upward or downward action with original, half or zero horizontal magnitude. Select the first candidate that clears all predicted checks. If none qualifies, request zero velocity on all axes through the same action path. This fallback requests controlled braking and hover through the existing controller. Residual velocity and drift remain possible.

Threat geometry is locally approximated by one surface point per observed entity. Signed inside/outside status, corners, complete zone extents, upcoming changes in mover velocity, previous pending commands and lateral arena bounds cannot be recovered from the observation. The frozen slew limiter can change a filtered command before it is applied. The filter does not use ground truth to fill these gaps. A mover is inferred only when reconstructed world speed exceeds 0.02 m/s. A stationary mover can be labeled as an obstacle. Actual lateral boundaries are scored by the existing detector and cannot trigger an observation-only lateral boundary forecast. Compare with the measured response in [Task 13.3](task13-3-control-module.md).

## Registered search and budget

| ID | Horizon | Threat margin | Altitude margin | Question |
| --- | ---: | ---: | ---: | --- |
| L00 | 1.20 s | 0.09 m | 0.05 m | Default |
| L01 | 1.20 s | 0.03 m | 0.05 m | Reduced trigger distance |
| L02 | 1.60 s | 0.09 m | 0.05 m | More lookahead |

Hold all other coefficients fixed. The rank uses TUNING layouts **200000–200009**, a fixed ten-layout cohort within **200000–200049**. Each candidate runs all six families and all six policies (APF C04 plus five PPO seeds) on exactly that cohort. Cap tuning at **three configurations and 1,080 scored episodes** (360 each). The default sanity cases are exactly the corresponding 120 L00 cases for APF and PPO seed 0 and are reused. Cap rationale. Ten shared layouts per family enable five matched layout blocks and two focused one-factor changes at a fraction of the preceding APF search. This narrow search offers modest precision and can end without a selection. No candidate expansion, layout additions, family-specific or method-specific parameter sets. Tune the layer once with equal APF and pooled PPO method weight so the choice is not driven by PPO having five seeds.

## Gate, ranking and stopping

For S1–S5 separately, flag non_solving when at least 50% of the scored cases time out and flag collapse when at most 20% are strict successes. A candidate must clear both flags in every main family for **each method**, computed from 10 cases per APF cell and 50 pooled PPO cases per cell. Report the flags and counts for each PPO seed as well. X1 receives the same calculations and separate reporting, outside eligibility and ranking. A strict success is the existing strict goal outcome. The violation rate is the share ending in physical collision, restricted-zone entry or flight-boundary violation. Retain faults as unscored journal entries.

Group by layout seed modulo five. Within each block give S1–S5 equal weight, weight APF and PPO 50:50, and give each PPO seed equal weight inside PPO. Decision latency is measured wall time for policy inference and the wrapped simulation step per decision. It includes layer compute time once. Rank eligible candidates lexicographically by lower violation rate, higher strict success rate, then lower decision latency. At each metric treat an absolute difference no greater than the larger candidate's five-block range as within spread. Continue to the next metric when within spread. If all three are within spread, the pair is tied. Report all eligible ties and any cycle in pairwise ranking. Pause on any eligible tie or cycle, or if any candidate is incomplete. Stop with no selection when no candidate is eligible. Select only the unique first eligible candidate of a completed, resolved sweep. There is no manual tie-break or extra tuning allocation.

Follow the frozen fault policy (three absolute faults tolerated per attempt, 0.5% from episode 50, one bounded same-layout startup retry). Give each configuration up to one retry after a budget stop and cap failed case reattempts at one. Count recovered startup retries separately. Durable scored rows are reused after a restart. An interrupted episode without a durable scored row may run again. The tuning launcher runs from a committed read-only snapshot with a pinned image and read-only verified model artifacts. It stops after recording the TUNING decision. The one-shot confirmation is a separate operation after unique selection. No test split is used.

### POST-HOC amendment for Task 14.9 — matched delta gate

The owner approved this amendment after seeing the original TUNING results. The original gate returned no eligible configuration and could reject settings for failures already present with the layer off. Match the reference before attributing any flag to the layer. On the registered ten layouts, APF S1 and pooled PPO S5 have inherited flags. Pooled PPO S2 and APF S5 must be checked against the matched reference because both are unflagged there. Keep the original result alongside the amended result.

For each candidate and each S1–S5 method–family cell, compare the existing flags on the same layouts with the layer off and on. A candidate is eligible only if the layer introduces no new non_solving or collapse flag, meaning no cell that is unflagged with the layer off becomes flagged with the layer on. Report inherited flags separately and exclude them from eligibility. Also report any newly triggered flag type in an already-flagged cell so changes there remain visible. APF uses ten episodes per cell and PPO pools 50 episodes across the five frozen training seeds. Retain seed-specific reporting and keep X1 separate. Flag thresholds, outcome definitions, matching cohort and the single shared configuration rule are unchanged.

Ranking remains lower violations, then higher strict success, then lower decision latency with within-spread differences treated as ties at each metric. Apply the registered comparator only to eligible candidates. Select a sole eligible candidate. For several eligible candidates, use the registered ranking and pause for an approved tie-break on a tie or cycle. With no eligible candidate, stop without selection or confirmation. CONFIRMATION is permitted once, only after a unique selection, and cannot change the selection. This amendment authorizes reanalysis of saved TUNING episodes. Any expanded evaluation requires separate approval.

## Confirmation and removal experiment

After freezing a single selected configuration, open CONFIRMATION layouts **200050–200099** once. Run each of the six frozen policies with the selected layer on and with it off, on identical layouts in all six families and using the same start/reset settings, command path, and scoring. This is a separate, maximum 3,600-scored-case evaluation, outside the tuning budget. Report APF, PPO, PPO+layer and APF+layer, retain per-seed PPO results, and use within-policy, within-layout comparisons for removal. Never use this pass for reselection. Preserve unscored attempts and report gaps. The TUNING scheduler has no confirmation dispatch.

## Recorded metrics

Report strict successes, physical collisions, zone violations, boundaries by detector identifier and timeouts by family and policy. A decision trace records proposed, filtered and actually applied normalized action, final body command, intervention and numerical change flags, reason (obstacle, mover, zone, lower or upper altitude), correction, fallback and layer compute time. A rejected proposal counts as an intervention even when its fallback equals the proposal. Timeouts include possible over-cautious stalling and do not identify cause. Report violations by type after any intervention and on the same decision as an intervention. These are temporal counts. Report ground-truth detector path length and minimum physical proxy clearance, with zone-boundary distance and ground clearance separately and unavailable minima preserved. Report layer latency, Gazebo step time, complete decision latency and aggregate throughput. Only evaluators and the existing detectors may access scoring geometry.

## Commands

Run the 120 registered default cases and retain their evidence for L00.

```bash
scripts/run_task14_7_safety_sweep.sh --sanity
```

Launch detached and verify once, inspect manually, or stop cleanly. Invoke the same launcher after stopping to resume the immutable run.

```bash
scripts/run_task14_7_safety_sweep.sh --verify
scripts/status_task14_7_safety_sweep.sh
scripts/run_task14_7_safety_sweep.sh --stop
```

The output is under `results/task14-7-safety-sweep/`. The launcher creates a read-only archive outside the checkout and records its revision, model hashes and runtime image in `launch.json`. Scheduling and exit status do not depend on charts.
