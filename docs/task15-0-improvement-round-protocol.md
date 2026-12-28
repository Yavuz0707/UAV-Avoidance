# Task 15.0 bounded pre-test improvement round

**POST-HOC.** This one-round amendment follows the APF finalist study, the full PPO chain, and the failed shared-layer gates. It tests improvements on TUNING only. The original choices, gate outcomes and effort accounting remain on record. The motivation is to reduce avoidable contacts and restricted-zone violations without turning the same episodes into timeouts. Changes and selection remain advisor-unconfirmed. Environment v3, observation v2, the 0.55 m start and goal, action limits, detectors, and the held-out partition remain fixed.

Use eight offline CPU workers, sequentially in **A → B → C**. Within each track run candidates and PPO replicas sequentially. A and B have no learning. C begins only after A and B finish without an unresolved pause. There is no confirmation or test dispatch in this queue. The owner must separately authorize any confirmation pass after a unique TUNING selection has been frozen and any full PPO chain after reviewing the probe.

## Fixed allocation and effort ledger

| Track | New settings and groups | New scored TUNING episodes | Decisions | Wall planning reserve |
| --- | --- | ---: | --- | ---: |
| A · shared layer | 4 settings × 6 families × 6 policies × 10 layouts, plus 3 existing settings × 6 families × 40 APF-only layouts | 2,160 (1,440 matched and 720 sensitivity) | At most 648,000 scored evaluation decisions | 1 h 45 min |
| B · unwrapped APF | 8 settings × 6 families × 50 layouts | 2,400 | At most 720,000 scored evaluation decisions | 1 h 45 min |
| C · unwrapped PPO probe | 2 variants × 2 families × 2 seeds × 6 checkpoints × 50 layouts | 2,400 | 1,000,000 checkpointed training decisions plus at most 720,000 scored evaluation decisions | 7 h 30 min |

The 300-decision episode horizon bounds scored evaluation steps. Journal infrastructure faults, unscored steps, retries, and discarded partial rollouts separately rather than adding them to any scoring denominator. PPO restart work may repeat uncommitted rollout steps and is logged apart from its fixed checkpointed training budgets. Wall reserves use about 104 decisions/s for layer runs, 130 decisions/s for prior APF runs, and 55–65 training decisions/s for PPO, with startup, checkpoint and validation allowances. The uninterrupted queue has an **11-hour** planning reserve. No candidate expansion, reassignment of unused budget, or additional round is authorized.

**Matched effort.** B and C both receive **eight 300-episode evaluation allocations**. An APF allocation is one shared coefficient setting across six families. A PPO allocation is one training variant–family–seed replica evaluated at six checkpoint points, including the untrained point. Identical scored-episode totals do not equate optimization work or independent evidence. PPO has two settings and learning decisions, and APF has eight deterministic settings, no learning, and broader family coverage. The earlier policy-search ledgers each used 3,600 scored episodes. Completing this round would bring each to **6,000 scored episodes**, with historical and new PPO learning measured separately (4.4M plus 1.0M training decisions). The earlier full PPO chain's 3.25M training decisions and 3,800 evaluations, prior diagnostics, and APF confirmation remain distinct historical expenditures. A uses its own shared-layer allocation. Its matched sample adds 240 APF and 1,200 PPO episodes, with 720 extra APF episodes explicitly reserved for sensitivity. The layer will see the same observation and command contract for both methods. Existing incumbents and layer-off references are reused at zero new cost. No unlogged training, validation, configuration changes, or runtime selection is permitted.

## A · less-cautious shared safety layer

| Setting | Prediction horizon (s) | Threat margin (m) | Altitude margin (m) |
| --- | ---: | ---: | ---: |
| L03 | 0.80 | 0.09 | 0.05 |
| L04 | 1.20 | 0.00 | 0.05 |
| L05 | 0.80 | 0.03 | 0.05 |
| L06 | 0.80 | 0.03 | 0.02 |

The four fixed settings test less lookahead and less soft clearance against the increased PPO S2/S5 timeouts. The hard body proxy, altitude bounds, response model, filter input, corrections, fallback, and terminal scoring stay fixed. Run each on matched layouts **200000–200009** in S1–S5 and X1 for frozen C04 and PPO seeds 0–4 (S5 final checkpoints for the main five, X1 finals for X1). Compare each method and family to the same saved layer-off cases. Report the original gate and the Task 14.9 delta gate. Eligibility requires no previously clear S1–S5 method–family cell to become flagged for collapse or non_solving. Report inherited flags and new flag types in already-flagged cells separately. X1 stays supplemental. Retain the registered equal-APF/PPO ranking with equal weight for S1–S5 and equal seed weights within PPO.

Approve the Task 14.9 sensitivity allocation for **L00–L02 only**. Evaluate C04 with those three existing settings on APF-only layouts **200010–200049** for all six families. Join their existing first ten layer-on outcomes and the saved full C04 layer-off data. The 50-layout APF-only analysis measures threshold sensitivity separately. It leaves the matched delta-gate cohort intact and cannot qualify an old setting or override the PPO blocker. Report intervention and fallback rates, paired outcome transitions, timing and post-intervention violations from the durable per-episode evidence.

## B · APF coefficient variants

Base every variant on frozen C04. The table gives the complete changes, with all omitted coefficients inherited. Relative-velocity padding targets S3 contacts. Tangential and seeded escape variants test whether earlier or stronger escape reduces S1/X1 stalling. These are hypotheses. The policies retain the same observation-only inputs and actuation limits. Each variant is a **single shared coefficient set** for all families. No layer is applied.

| Variant | Coefficient changes from C04 |
| --- | --- |
| B01 | Closing lookahead 1.10 s, closing cap 0.55 m |
| B02 | Closing lookahead 1.60 s, closing cap 0.70 m |
| B03 | Tangent escape, gain 0.30, stagnation threshold 0.28 |
| B04 | Tangent escape, gain 0.42, stagnation threshold 0.40 |
| B05 | Seeded escape, gain 0.30, stagnation threshold 0.24 |
| B06 | Seeded escape, gain 0.45, stagnation threshold 0.35 |
| B07 | B02 closing settings plus B03 tangent settings |
| B08 | B02 closing settings plus B05 seeded settings |

Evaluate each on **200000–200049** across all six families. Keep saved C04 as an incumbent in the ranking without additional cases. Apply Task 14.6's main-five completeness, collapse and non_solving gate. Retain six equal family weights for ranking, including X1, and report X1 separately from eligibility. Use comparable active decision timing and disclose that C04's timing comes from an earlier run.

### POST-HOC amendment for the Track B tie (Task 15.2)

The owner approved paired layout-block wins after eligible pairwise ties paused Track B. The tie review showed that both proposed options leave B01 in the first tier. This amendment applies only to originally tied Track B pairs and keeps every strict comparison and gate decision under the registered rule.

For a tied pair, compare the candidates within each of the same five modulo-five blocks, using the existing six equal family weights and metric definitions. Count a block as a win for the lower violation rate. Equal values contribute no win (numerical tolerance 1e-12). The candidate with more block wins takes that pair. If the vote counts tie, repeat the block votes for higher strict success, then for lower active decision latency. A pair still tied after all three votes remains unresolved. Recompute the ranking from these pairwise comparisons and pause on any remaining tie or cycle. Freeze a unique top eligible configuration before opening CONFIRMATION. The owner authorized one CONFIRMATION pass for that configuration on layouts 200050–200099 in all six families, with the existing APF runtime and no reselection afterward.

Track A remains at no layer selected. Reporting L00 as a gate-failing PPO+layer or APF+layer reference requires separate owner approval. After closing B, resume only the already-registered Track C in its original snapshot. This amendment does not apply to Track C.

## C · bounded PPO probe

Fresh CPU PPO and fresh VecNormalize per replica. Use S2 and S5, seeds 0 and 1, **100% current-family training sampling**, no layer, and the frozen v3/v2 C2 setup including vertical scale 0.25, progress 2.0 and slew 0.5. Hold all PPO hyperparameters fixed. The S5 chain diagnosis logged 145 physical contacts across 250 episodes, and the S2/S5 probes had unequal seed and family learning curves. Test the reward-incentive and insufficient-budget hypotheses separately.

| Variant | Training decisions per replica | Training change | Deterministic TUNING checkpoints |
| --- | ---: | --- | --- |
| P01 | 100,000 | Multiply collision, zone and boundary penalty magnitudes by 1.5, to 7.5, 6.0 and 6.0 | 0, 25k, 50k, 75k, 90k, 100k |
| P02 | 150,000 | Original C2 reward with a fixed additional 50k of learning | 0, 25k, 50k, 75k, 100k, 150k |

Evaluate every checkpoint on **200000–200049** for the replica's family, without updating normalization or models. Use common 100k checkpoint outcomes for ranking across variants. The Task 13.20 gate applies at 100k to every replica. Require at least 25/50 goals, at least the historical strict-goal floor, and at most the historical combined contact, zone and boundary ceiling. The historic (goal floor, violation ceiling) pairs are S2 seed 0 (11, 39), S2 seed 1 (33, 17), S5 seed 0 (3, 45), and S5 seed 1 (0, 49). Apply those same guardrails again at P02's final 150k point before it can be recommended. Report per-seed outcomes, both descriptive flags, and lower-boundary share. Pause for owner review if the seeds disagree on gate passage. Any candidate returned by the probe remains a recommendation requiring explicit approval before a full chain. The extra evaluations are registered learning-curve measurements. They cannot trigger early stopping, extra checkpoints or a budget extension.

## Shared ranking, recovery and stopping

Violations are terminal physical contact, restricted-zone entry and flight-boundary endings. Rank complete eligible candidates by **lower violation rate, higher strict success, then lower active decision latency**. Use five matched layout-ID modulo-five blocks. Compare differences at each metric against the larger candidate's range across blocks as in the existing protocol. For C weight both families and both seeds equally inside each block. An eligible pair tied across all metrics or an unresolved cycle pauses the queue for owner approval. An incomplete candidate also pauses it after the bounded retry allowance. An empty eligible set records no selection and allows the next independent track to proceed. No manual tie-break, confirmation, test access or automatic artifact promotion. The queue is allowed to stop early with unspent later budgets.

Use the Task 13.13 fault rule. The 0.5% budget applies from episode 50 and only after more than three faults. Recover through one same-layout startup retry before action, one scheduler retry after an exhausted attempt budget, and at most one rerun of a failed scored identity. Keep outcomes, fault records and decisions from attempted work distinct. Persist each completed evaluation row and each configuration assessment. PPO saves atomically every 5k with model, optimizer, VecNormalize, RNG and layout cursor. Resume unfinished work from the same snapshot and last durable state. There are no chart subprocesses in the queue.

```bash
scripts/run_task15_0_improvement.sh --verify
scripts/status_task15_0_improvement.sh
scripts/run_task15_0_improvement.sh --stop
```

The unflagged launch command resumes an interrupted queue from `results/task15-0-improvement/`. A registered pause requires a separate owner decision before proceeding. Subdirectories A, B and C keep evaluations and checkpoints separate. The detached container mounts the Git archive, reproducible runtime, checksummed saved TUNING references and model files read-only. The writable evidence records its source commit and pinned CPU image. The stop command targets only this container.
