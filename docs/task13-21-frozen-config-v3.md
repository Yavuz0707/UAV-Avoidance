# Task 13.21 frozen environment v3 and observation v2

Frozen **2026-12-22 UTC** for the proposed full-chain experiment. Approval to launch remains pending.

## Completed Task 13.20 probe

All four replicas produced `complete.json`, reached **100,000 training decisions** and supplied all validation points at 0, 50k and 100k. The offline audit loaded **84 checkpoints**, covering every 5,000-decision step from zero through 100k, including archived members. It verified all **252 SHA-256 hashes**, model timesteps and 42-value spaces, finite policy and optimizer tensors, optimizer state after step zero, finite VecNormalize moments, and saved RNG and episode cursors. The 600 logged TUNING episodes used exactly the enrolled seed lists and had no scored faults. The scheduler reported four completions and no failed or retried replicas. The start at 50k is an ordinary checkpoint segment boundary. [Checkpoint audit and final hashes](../results/task13-21-v3-closing/probe-audit.json)

| Family | Seed | Step | Strict / 50 | Contact | Zone | Boundary | Timeout | Lower / 50 | Lower / boundary | Gate components failed at 100k |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| S2 | 0 | 50k | 13 | 0 | 0 | 37 | 0 | 37 (74%) | 100% | — |
| S2 | 0 | 100k | **35** | 0 | 0 | 11 | 4 | 11 (22%) | 100% | None |
| S2 | 1 | 50k | 3 | 0 | 0 | 31 | 16 | 31 (62%) | 100% | — |
| S2 | 1 | 100k | **38** | 0 | 0 | 0 | 12 | 0 (0%) | — | None |
| S5 | 0 | 50k | 1 | 16 | 1 | 32 | 0 | 0 (0%) | 0% | — |
| S5 | 0 | 100k | **16** | 5 | 9 | 11 | 9 | 3 (6%) | 27.3% | Absolute 25/50 floor |
| S5 | 1 | 50k | 7 | 8 | 4 | 11 | 20 | 11 (22%) | 100% | — |
| S5 | 1 | 100k | **29** | 4 | 0 | 14 | 3 | 14 (28%) | 100% | None |

All 200 untrained-reference episodes timed out. Strict successes rose by **22, 35, 15 and 22** respectively from 50k to 100k. These checkpoints establish the direction between two samples. The shape between the samples and the slope beyond 100k remain unmeasured. At 100k all four replicas cleared their historical success and violation guardrails. Three also cleared the common floor of 25/50. S5 seed 0 and seed 1 disagreed. No seed was selected. All final collapse and non_solving flags were false. At 50k, the strict-success collapse indicator applied to S2 seed 1 and both S5 seeds. [Preregistered gate](task13-20-probe-protocol.md)

### S5 seed 0 terminal identities and timeouts

The 50k contact endpoints were **3 static obstacles and 13 moving boxes**, with **1 restricted zone**, **29 upper-X** and **3 upper-Y** boundary endings. At 100k there were **5 static contacts**, **0 moving contacts**, **9 restricted-zone entries**, **8 upper-X** and **3 lower-Z** boundary endings, alongside 16 goals and 9 timeouts. Each exact scoped collision pair and zone event is preserved in the original validation logs. The lower boundary accounted for 3/50 episodes and 3/11 boundary endings at 100k.

Seven of the nine final timeouts entered the **0.60 m** near-goal sphere. None entered the **0.30 m** goal sphere or ended in the near-goal sphere. Minimum distance to the goal was **0.309–0.773 m** across episodes, with median **0.475 m**. Cumulative near-goal time had a **2.272 s** median and a **3.980 s** maximum over 30 s. Terminal goal distance was **1.004–2.711 m**, with median **1.791 m**. The endpoint altitudes ranged from **0.396–0.524 m**. These logs establish approach followed by termination farther from the goal. They do not locate an XYZ dwell area or give the chronology of those approaches.

### S2 seed 1 timeouts

The **12** final timeouts spent **0.0 s** in the 0.60 m near-goal band. Their closest distances were **0.724–1.164 m**, median **0.993 m**. They ended **0.982–1.676 m** from the goal, median **1.390 m**, at altitudes **0.489–0.615 m**. Path lengths were **14.772–15.071 m** in 30 s, so the episodes involved substantial travel. Saved logs contain radial aggregates and endpoint altitude. The exact dwell location, final-window motion, gap side and orbiting remain unverified. No replay was run to fill those gaps. [Per-timeout diagnostics](../results/task13-21-v3-closing/probe-audit.json)

The post-probe suite passed **268 unit and benchmark tests, two live Transport integrations and 15 Gazebo regressions**. Five sealed-layout checks and four fixtures that train CartPole were skipped. The audit opened saved checkpoints on CPU without starting Gazebo episodes or training. [Test log](../results/task13-21-v3-closing/tests.log)

## Frozen settings

| Component | Frozen value |
| --- | --- |
| Environment | v3, nominal start and goal **0.55 m**. Ground spawn Z **0.075 m**. Command **0.124 m/s** upward for 4.0 simulated s, then zero for 2.6 s using the existing controller. Measured settled height in Task 13.19 was 0.547815 m. |
| Physical and terminal contract | 4 ms ticks, 25 ticks per decision, 30 s episode horizon, 0.37 m body proxy, 0.30 m 3D goal radius. Contact, virtual-zone, goal and flight-boundary detectors retain their existing semantics. World timing and mover schedules remain fixed. |
| Observation | v2, **42 float32 values**. The legacy 36-value prefix describes ego/goal state and up to three sorted threat records. Slots retain their presence flags. Three aligned zone flags and S2 opening X/Y offset and width extend the prefix. Missing records use the existing masks. CPA horizon 10 s, epsilon 1e-12 and clearance margin 0.15 m. |
| Action | Three finite normalized directions in [-1, 1]. Apply **z_action_scale 0.25** before the **0.5** per-component slew limit, rotate horizontal commands by measured yaw into body coordinates, and use 0.5 m/s scaling and zero yaw rate. |
| Reward | Progress **2.0**, goal **5.0**, contact **5.0**, zone **4.0**, boundary **4.0**, margin **0.15**, action change **0.05** and time **0.01**. The final six terms are penalty magnitudes. |
| PPO | CPU MlpPolicy with distinct 64×64 actor and critic, eight workers, 125 rollout steps per worker, minibatches of 125, ten optimization epochs, learning rate 0.0003, clip 0.2, gamma 0.99, GAE lambda 0.95, entropy coefficient 0, value coefficient 0.5, and gradient clipping 0.5. |
| Normalization | Fresh 42-value VecNormalize at the beginning of each seed's S1 run. Carry paired model and statistics through that seed's chain. Train with normalized observations and discounted reward. Freeze observation statistics and report raw rewards for deterministic validation. |
| Fault policy | Three absolute faults tolerated per attempt. Trigger the 0.5% limit only from episode 50 and when faults exceed three. Log all faults separately from algorithm outcomes. Use one bounded same-layout startup retry before the first action without changing the seed cursor. Use one scheduler retry from the last verified checkpoint, then preserve a failed-twice record and block its downstream chain dependencies. |

Advisor-unconfirmed items are the underlying sensor and action conventions, vertical scale and slew, reward coefficients, the 0.55 m coupled start and goal convention and its readiness tolerances, observation v2 slot and CPA conventions, historical gate and tie-break choices, and the proposed stage budgets and mixed curriculum. The earlier verbal go-ahead informed implementation without settling these methodological choices. [Original C2 freeze](task13-11-frozen-config.md) · [Environment and observation parity checks](task13-19-env-v3-inference.md)

The original PPO tuning was **S1-only under observation v1 and 0.45 m**. Learned-policy validation of the new observation and altitude configuration is limited to **S2 and S5 with two training seeds**, fresh single-family training and the fixed TUNING layouts. Separate reference-controller checks covered other families. They establish scenario behavior under the scripted references. They do not establish PPO transfer, retention, learned performance in other families, held-out generalization or physical flight fidelity.

To repeat the file-only audit, use the project's existing network-disabled CPU container with the workspace mounted read-only and an output directory mounted at `/evidence`.

```bash
/usr/bin/python3 -B tests/task13-21-audit.py \
  --root results/task13-20-v3-probe --output /evidence/probe-audit.json
```
