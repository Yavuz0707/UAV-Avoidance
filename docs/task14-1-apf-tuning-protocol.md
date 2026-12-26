# Task 14.1 APF baseline and registered tuning protocol

The baseline runs in civilian Gazebo environment v3 with the existing 0.55 m nominal start and goal and the 42-value observation v2. It receives raw observations from the same frame and cadence as PPO. One configuration applies to **S1–S5 and X1**. Per-family coefficient sets are prohibited. Both methods use the same command envelope and will use the same safety layer when that layer is evaluated. This protocol covers the unwrapped baseline. [Frozen environment and observation](task13-21-frozen-config-v3.md)

## Policy and action interface

Call `APFPolicy(config).action(observation, episode_seed=layout_seed)` to propose a normalized world-frame action. The policy has no simulator or layout handle. Pass the action through `UAVAvoidanceEnv.step` for the common vertical scaling, slew and body conversion. The existing `UAVAvoidanceEnv(..., action_filter=filter_action)` hook can later wrap the proposed action at the same point used for PPO. The APF carries no filter of its own.

- Goal attraction multiplies the goal offset by its gain and caps the vector magnitude. A proportional term opposes measured ego velocity.
- Each present record repels away from its observed nearest-surface vector. Effective clearance is the vector length minus the **0.37 m proxy**, **0.15 m margin** and optional closing-speed expansion. Project relative velocity onto the line to the surface. Use only the positive closing speed. Apply the capped expansion when predicted CPA is in the future within 10 s and its clearance is within the repulsion influence. Repulsion rises linearly from zero at the influence distance to its capped value at zero clearance. Zone flags multiply repulsion for virtual zones. A zero-length surface vector provides no direction and contributes zero.
- Altitude keep-away adds a vertical term within the configured band above the public **0.37 m** center lower bound and below **2.63 m** center upper bound. It consumes measured altitude and leaves the detectors and command limits in place.
- The S2 gap fields contribute a signed lateral action toward the opening. The term is active when positive width is present and the gap plane lies between the drone and goal in X. It fades with axial distance and divides lateral error by the body- and margin-adjusted half-width before capping. The same rule operates on every observation. It has no family-name input or stored route.
- The optional escape terms activate when horizontal net action is small, a threat is active, and horizontal goal distance exceeds the goal radius. The tangent is perpendicular to the strongest observed threat direction in XY, with goalward sign where distinguishable. The seeded variant adds a small horizontal perturbation with a reproducible heading derived from the episode seed. Repeated stagnation within an episode uses the same heading. These are local heuristics and do not guarantee escape.
- Attitude is part of the available observation. The policy uses world-frame vectors and leaves the shared body conversion to the environment.

## Coefficients and candidates

All coefficients and validation ranges live in `APFConfig`. The ranges bound implementation inputs. The registered sweep uses only the finite candidate set below. Every non-default candidate changes one field of the default configuration.

| Field | Default | Allowed range | Registered alternatives |
| --- | ---: | --- | --- |
| attraction_gain | 0.8 | 0–3 | 0.45, 1.30 |
| attraction_limit | 0.8 | 0–1 | 0.55, 1.00 |
| velocity_damping | 0.35 | 0–2 | 0, 0.70 |
| repulsion_gain | 1.0 | 0–3 | 0.55, 1.65 |
| influence_m | 0.8 | 0.1–2 m | 0.50, 1.20 m |
| closing_lookahead_s | 0.7 | 0–2 s | 0, 1.40 s |
| closing_cap_m | 0.45 | 0–1 m | Fixed |
| zone_multiplier | 1.2 | 1–3 | 1.00, 1.80 |
| altitude_gain | 0.65 | 0–3 | 0.30, 1.25 |
| altitude_band_m | 0.17 | 0.02–0.50 m | Fixed |
| gap_gain | 0.85 | 0–3 | 0.40, 1.40 |
| gap_lookahead_m | 3.0 | 0.25–5 m | Fixed |
| escape_gain | 0.18 | 0–0.60 | Fixed |
| stagnation_threshold | 0.12 | 0–0.50 | Fixed |
| escape_mode | off | off, tangent, seeded | tangent, seeded |

## Equal-effort budget and stage allocation

The cap is **21 configurations and 3,600 scored TUNING episodes**. The 21 includes the default and all 20 registered alternatives. For configuration exposure, the cap allocates up to three deterministic APF settings per each of the seven original PPO tuning configurations. This is a budget mapping across different algorithm classes. The episode cap matches the 2,400 scored PPO tuning episodes plus 1,200 v2/v3 probe episodes, including the 400 untrained PPO references. APF therefore receives one scored outcome per candidate, family and layout. It receives no additional run for a PPO training seed. The 4.4M PPO training decisions remain in the effort ledger because APF has no equivalent learning phase. The full chain's separate 3.25M decisions and 3,800 monitoring episodes stay outside this tuning allocation. Report measured worker time and simulator decisions for APF alongside episode and configuration counts. [PPO effort ledger](task13-21-full-chain-plan.md)

1. Screen all 21 configurations on **200000–200019** across all six families for **2,520 episodes**. Compute the registered screening ranking. Advance at most six candidates.
2. For each advanced candidate, score its remaining layouts **200020–200049** in all six families, using up to **1,080 additional episodes**. Pool each candidate's unique episodes across the two groups. Make final ranking and validity decisions on the full **200000–200049** TUNING set.
3. Reuse the Task 14.1 sanity evidence for the default's first ten layouts only if the config, simulator provenance, scored episode definition and reference inputs match the approved sweep. The sanity uses the same eight-worker independent scheduling and records per-episode timing. If operational timing comparability requires a new measured invocation, count each scored identifier once and charge the extra simulator work separately against the 3,600 episode allocation by reducing the finalist count as needed. Never report repeated outcomes as independent evidence.

## Ranking and stopping rule

Report S1–S5 and X1 separately. For ranking, weight the six families equally. Violations are contact, zone entry or flight-boundary endings. Rank lexicographically by **lower violation rate**, then **higher strict success**, then **lower mean active decision latency**. Latency covers policy computation plus the environment step, excluding initial reset, output serialization and plotting. Use eight workers, identical measurement and a fixed candidate order. Preserve policy-only timing as a separate metric.

Deterministic APF has no training-seed spread. Use five paired disjoint blocks of layout IDs shared across candidates and families. Assign blocks by layout seed modulo five, which gives four layouts per family per block at screening and ten at full TUNING. For each metric compute the equally weighted family result per block and the range across blocks. A difference no larger than the larger of the two candidates' ranges is a tie on that metric. Advance to the next registered metric only on a tie. Report shared rank when all three tie. If a tied group crosses the finalist cutoff, advance only candidates strictly above it and pause for resolution before spending reserved finalist episodes.

At full TUNING flag a family **non_solving** at ≥50% timeouts and **collapse** at ≤20% strict success. A candidate is eligible for selection only with all required valid episodes and neither flag in any family. Report all candidates' per-family flags and outcomes even when ineligible. Failed infrastructure episodes remain in the journal, outside the scoring denominator. Retry an invalid episode once with the same layout and parameters. An unresolved episode leaves its candidate incomplete. Stop after the registered two stages, when the budget is exhausted, or at an unresolved finalist cutoff. If all candidates are ineligible or the final rank is shared, report that result and leave confirmation pending.

Only after explicit approval and one unambiguous TUNING selection, evaluate the chosen configuration once on **CONFIRMATION seeds 200050–200099** per family. Freeze the configuration before opening those layouts and preserve the result without reselection. Keep the test split sealed. Task 14.1 authorizes the single default sanity run, with tuning and confirmation pending.

## Default sanity evidence

The default coefficients from protocol commit `769d38b` completed **60 episodes** on TUNING seeds **200000–200009**, with ten layouts per family, eight workers, zero startup retries and no scored faults. The default used escape mode `off`. No coefficient was changed after seeing the results.

| Family | Strict goal | Physical contact | Zone | Boundary | Timeout |
| --- | ---: | ---: | ---: | ---: | ---: |
| S1 | 4 | 0 | 0 | 0 | 6 |
| S2 | 10 | 0 | 0 | 0 | 0 |
| S3 | 4 | 6 | 0 | 0 | 0 |
| S4 | 7 | 3 | 0 | 0 | 0 |
| S5 | 2 | 3 | 0 | 0 | 5 |
| X1 | 4 | 0 | 0 | 0 | 6 |

All 12 contacts were with the moving box. The run processed **13,910 decisions in 104.35 wall seconds**, or **133.31 decisions/s** in aggregate and **13.31 simulated seconds per wall second**. Policy-only latency averaged **0.086 ms** (p95 **0.170 ms**), compared with **42.45 ms** for the Gazebo step (p95 **44.79 ms**). The policy consumed about **0.20%** of the Gazebo step time. These timings apply to this offline eight-worker run.

Run with the existing CPU image and offline Gazebo ledger mount used for Task 13.19, with the workspace read-only and a fresh writable output directory at `/evidence`.

```bash
/usr/bin/python3 -B tests/task14-1-apf-sanity.py --workers 8 \
  --output /evidence/sanity.jsonl
```

The scoped suite passed **276 unit and benchmark tests**, two Transport integrations and all 15 Gazebo regressions. Eight new tests cover APF terms and action plumbing. Five sealed-layout fixtures and four tests with a CartPole training fixture were skipped. Gymnasium reported its existing warnings about unbounded observation limits and passed the interface check. Escape variants were exercised in units. Their Gazebo performance, tuning validity across the full layout set, safety-layer effects and held-out performance remain unverified. [Sanity metrics and raw-log hash](../results/task14-1-apf/sanity.summary.json) · [Test log](../results/task14-1-apf/tests.log)

## POST-HOC amendment for finalist advancement

The owner approved this amendment after the 20-layout screening results were available. The registered comparator produced a cycle. **C00 beat C03 on strict success, C03 beat C08 on latency, and C08 beat C00 on violations.** Every candidate had an incoming loss, and the scheduler had no first tier. The original paused screen, pairwise comparisons and ranges remain part of the record. [Screening-stop audit](task14-3-apf-screening-stop.md)

For finalist advancement only, order the complete screened candidates lexicographically by **pooled point estimates** in the existing metric order: lower violations, higher strict success, then lower active-decision latency. Advance the first **six**. There is no manual selection. An exact pooled tie at the cutoff would pause again. The saved point estimates produce **C08, C03, C06, C10, C04 and C12**, in that order. Each candidate is one coefficient set shared across S1–S5 and X1.

Use the reserved **1,080** scored episodes for the disjoint remaining 30 TUNING layouts per family for these six candidates. The original full-layout validity gate, collapse and non_solving flags, paired-block spreads, tie reporting and final ranking all still apply. The earlier screen is still part of the effort ledger. A final tie, unresolved comparison cycle or lack of eligible candidates leaves confirmation unopened. The owner's Task 14.4 instruction authorizes one confirmation pass only if the registered final rule produces a single selected configuration. Freeze that choice and preserve confirmation evidence without re-selection.

## POST-HOC amendment for the final validity gate

The owner approved this change after the finalist outcomes were available. The original gate included the supplementary X1 family. The PPO selection gates were used on the S2/S5 probes within the main-five comparison, while X1 remained a separate supplementary branch. The original APF gate left no eligible finalist. [Original finalist closure](task14-5-apf-final.md)

Apply the final validity gate to the **main five families S1–S5**. Report X1 separately with its non_solving and collapse flags. Each finalist must still provide every required valid TUNING episode. The thresholds remain at least 50% timeouts for non_solving and at most 20% strict success for collapse. Report the original six-family gate and the amended gate side by side for every finalist.

All other rules remain in force, including a single shared coefficient set, the existing ranking metrics and family weights, and the registered paired-block spread and tie rules. If exactly one complete finalist is eligible, select it. If several are eligible, use the registered ranking and preserve a tie or unresolved comparison for owner approval. If none is eligible, stop. The owner authorized one confirmation pass for a unique selection on **200050–200099 in all six families**, including X1. Freeze the choice before that pass and retain it after the result. No new tuning or test evaluation is authorized.
