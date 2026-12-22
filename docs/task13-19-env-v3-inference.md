# Task 13.19 environment v3 inference at 0.55 m

## Environment flag

Enable the altitude profile with `EnvironmentConfig(..., environment_version="v3", observation_version="v2")`. Environment v2 and observation v1 remain the defaults. The two version flags are independent. V3 keeps the base layout identity, horizontal geometry, mover trajectories, world clock, controller configuration, action scaling, detector definitions, and the 0.30 m 3D goal radius. The nominal start and goal Z both become **0.55 m**. The ground-level reference markers retain their original geometry.

The X3 still materializes at **0.075 m**. Startup sends **+0.124 m/s** vertical velocity for **4.0 s** and zero vertical velocity for **2.6 s** using the existing controller, at the 4 ms physics timestep. It does not call `set_pose`. The model-origin lower boundary remains **0.37 m**. The ordinary startup guard also remains in place. V3 adds a readiness check for altitude within 0.020 m of nominal, vertical speed magnitude at most 0.015 m/s and altitude variation at most 0.009 m across the last 0.6 s. V3 is threaded through the ordinary and prepared-server paths. [Task 13.18 altitude analysis](task13-18-altitude-analysis.md)

## Evidence design

- **Repeatability.** Five resets with the same RNG seed, S2 layout 200000, and the same 30 actions. All five were actual prepared-server handoffs. Each returned height **0.547814877 m**, within **0.548 ± 0.005 m**, and the goal was 0.55 m. The 751 matched physics poses per reset, full physics tick digests, observations, rewards and simulation timestamps agreed. Maximum position deviation was **0.0 m**. The first live check found a missing version keyword in the remote constructor. The constructor was corrected and the five-reset check reran successfully. The failed initialization produced no scored episode.
- **References.** The Task 13.7 altitude-hold witness and straight body twists were replayed after the v3 Gym environment's reset, using its regular Gazebo session and terminal tracker. Seeds 200000–200009 were used per family, including X1. This matches the command path used for the Task 13.18 comparison. The audit uses the saved Task 13.18 per-episode records at 0.55 m. Their raw file SHA-256 matched the committed Task 13.18 summary.
- **Frozen PPO.** The saved 100k Task 13.17 checkpoints for S2 and S5, training seeds 0 and 1, were loaded in CPU inference mode together with their matching frozen VecNormalize state. Model and normalization hashes were verified. Every checkpoint ran deterministically on all TUNING layouts 200000–200049 in both v2 and v3. The 36-feature v1 main-training checkpoints fall outside the 42-feature contract and were excluded. Neither observations nor rewards were used for optimization.

The historical gate comes from Task 13.16, before the Task 13.17 runs. The evaluation records the three components independently: at least 25/50 strict successes, at least the historical success count for that family and seed, and no more than its historical total contacts, zones and boundary violations. Those historical success/violation pairs are S2 seed 0 **11/39**, S2 seed 1 **33/17**, S5 seed 0 **3/45** and S5 seed 1 **0/49**. Timeouts are separate. Collapse means at most 20% strict success. Non-solving means at least 50% timeouts. [Task 13.16 gate](task13-16-observation-v2.md) · [Task 13.17 registered protocol](task13-17-probe-protocol.md)

## Results

All **120** reference pairs matched Task 13.18 in outcome, terminal identifier and collision evidence. The maximum elapsed-time difference was **0 ns**. All 60 witness episodes reached the goal. Straight reached the goal on 4/10 layouts for every family except S3, where it reached 3/10. The matched simulation finishes show reproducibility of the reference paths at 0.55 m on these layouts.

| Family | Seed | Environment | Strict / 50 | Contacts | Zones | Boundaries | Timeouts | Lower / 50 | Lower / boundary | Failed gate components |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| S2 | 0 | v2 | 18 | 0 | 0 | 30 | 2 | 30 (60%) | 100% | 25/50 success |
| S2 | 0 | v3 | 27 | 0 | 0 | 4 | 19 | 4 (8%) | 100% | None |
| S2 | 1 | v2 | 29 | 0 | 0 | 21 | 0 | 21 (42%) | 100% | historical success, violation ceiling |
| S2 | 1 | v3 | 28 | 0 | 0 | 20 | 2 | 20 (40%) | 100% | historical success, violation ceiling |
| S5 | 0 | v2 | 6 | 11 | 16 | 1 | 16 | 0 (0%) | 0% | 25/50 success |
| S5 | 0 | v3 | 9 | 6 | 22 | 1 | 12 | 0 (0%) | 0% | 25/50 success |
| S5 | 1 | v2 | 14 | 17 | 5 | 14 | 0 | 1 (2%) | 7% | 25/50 success |
| S5 | 1 | v3 | 13 | 17 | 10 | 10 | 0 | 0 (0%) | 0% | 25/50 success |

The v2 controls reproduced all **200** saved per-layout outcome categories. Both arms scored 200 episodes, with 2 recovered startup retries across the policy and reference trials. Final inference did not discard any policy or reference case.

| Family | Seed | Strict change | Lower-boundary change | Total violation change | V3 collapse | V3 non-solving |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| S2 | 0 | +9 | -26 | -26 | false | false |
| S2 | 1 | -1 | -1 | -1 | false | false |
| S5 | 0 | +3 | +0 | +1 | true | false |
| S5 | 1 | -1 | -1 | +1 | false | false |

Only S2 seed 0 passed all three gate components with v3. Of its 30 former lower-boundary endings, nine became strict goals, 17 became timeouts and four remained lower-boundary endings. S2 seed 1 still missed the historical success floor and violation ceiling. Both S5 seeds stayed below 25/50, and their zone endings rose from 16 to 22 and from 5 to 10.

The table measures how the same frozen policies respond when both the reset and goal altitude change. It cannot isolate the contribution of the added lower-boundary margin from the changed goal or observation distribution. Per-layout transitions and the gate booleans are retained in the evidence. No policy or environment was selected based on this inference check.

[Frozen policy replay rows](../results/task13-19-env-v3/policy-episodes.csv) · [Reference episodes and original terminal records](../results/task13-19-env-v3/reference-pairs.json) · [Gate, transitions and repeatability evidence](../results/task13-19-env-v3/summary.json)

## Proposed next probe, pending approval

Run four fresh 100k-decision training replicas at **0.55 m** in environment v3 with observation v2: S2 and S5, seeds 0 and 1, direct fresh PPO and VecNormalize initialization for each replica. Retain the Task 13.17 frozen C2 settings, eight workers, 100% current-family training layouts, 5k checkpoints, startup retry and fault policy. Use the same 50 TUNING layouts for deterministic step-0, 50k and 100k evaluation. Keep the Task 13.17 run as the paired training reference. The proposed training budget is 400k decisions before validation.

Before launch, freeze the same gate and reporting rule: at 100k each seed must reach at least 25/50 and its historical strict-success floor, while its summed contact, zone and boundary count stays at or below its historical ceiling. Report every replicate, per-type violations, timeouts, lower-boundary share, collapse and non-solving. Preserve the seed disagreements and wait for the owner's decision. Any later confirmation or test evaluation requires its own frozen v3 protocol. No such allocation or retraining happened here.

## Verification and reproduction

The full scoped suite passed **268 unit and benchmark tests**, both offline Transport integrations and all **15 Gazebo regressions**. It exercised the existing v1/v2 observation and detector fixtures and five new v3 unit tests. Five sealed-layout tests and four tasks whose class setup trains a CartPole checkpoint were skipped. No PPO training, APF, confirmation split or sealed test layout was used.

Unverified items include v3 training performance, causality of altitude margin, behavior on other seeds and action sequences, and any production or real-world flight claim. The five-reset check used one layout and one action sequence. The saved main-training v1 checkpoints were not loaded.

From the WSL repo root, use the Task 13.16 offline Docker invocation with the existing Task 13.9 runtime and ledger plugin. Mount a fresh output directory as `/evidence`. The Task 13.17 checkpoints and the local raw Task 13.18 reference file must be available read-only in the workspace.

```bash
/usr/bin/python3 -B tests/task13-19-v3-inference.py --workers 12 --output /evidence/inference.jsonl
/usr/bin/python3 -B tests/task13-19-v3-inference.py --repeat-only --output /evidence/repeatability.jsonl
/usr/bin/python3 -B tests/task13-16-unit-checks.py
for world in empty civilian_demo; do
  timeout --kill-after=5s 30s /usr/bin/python3 -B tests/gazebo-transport-integration.py "$world"
done
/usr/bin/python3 -B tests/gazebo-regression.py
```

[Offline test log](../results/task13-19-env-v3/tests.log)
