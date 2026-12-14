# Task 13.11 frozen configuration

Frozen December 14, 2026, Istanbul time. C2 is the selected S1 candidate. The post-hoc, advisor-unconfirmed tie-break was committed as f9701f4 before confirmation was opened. The tied configurations remain statistically indistinguishable on the available data. The selection is a procedural choice for confirmation and the proposed next phase. [Approved protocol](task13-10-tuning-protocol.md)

## Selection from pooled tuning results

Gate coverage was C0 4/5, C2 5/5, C3 5/5 and C7 2/3. The historical tied arms C1 and C5 each passed 1/2. Only C2 and C3 reached the highest gate-pass fraction. Their common passing training seeds were 0–4. Each row is based on 50 TUNING episodes per checkpoint. Entries give violations, strict successes, and latency in milliseconds. The lower violation count decided every seed.

| Training seed | C2 | C3 | Paired win |
| ---: | --- | --- | --- |
| 0 | 7 / 43 / 72.23 | 1 / 46 / 64.23 | C3 |
| 1 | 3 / 45 / 62.43 | 4 / 46 / 62.38 | C2 |
| 2 | 1 / 48 / 63.74 | 5 / 45 / 61.40 | C2 |
| 3 | 16 / 34 / 68.64 | 6 / 35 / 61.86 | C3 |
| 4 | 1 / 35 / 60.50 | 8 / 42 / 63.11 | C2 |

C2 won **3–2**. The historical ungated and amended ranks are preserved in the round-two report. [Paired calculation](../results/task13-11/tie-break.json) · [Round-two results](task13-10-tuning-results-round2.md)

## One-time confirmation

Each of the five selected final C2 checkpoints was scored once on the same 50 confirmation layouts, 200050–200099, with its saved normalization frozen and deterministic policy actions. Each cell reports violation count / strict success count / timeout count / lower-boundary count / mean decision latency in ms. TUNING and CONFIRMATION each contribute 50 episodes per training seed.

| Training seed | TUNING | CONFIRMATION | Scored faults / infrastructure faults |
| ---: | --- | --- | --- |
| 0 | 7 / 43 / 0 / 6 / 72.23 | 5 / 45 / 0 / 5 / 64.19 | 0 / 0 |
| 1 | 3 / 45 / 2 / 2 / 62.43 | 5 / 45 / 0 / 5 / 64.00 | 0 / 0 |
| 2 | 1 / 48 / 1 / 0 / 63.74 | 1 / 46 / 3 / 0 / 64.23 | 0 / 0 |
| 3 | 16 / 34 / 0 / 11 / 68.64 | 16 / 34 / 0 / 13 / 65.43 | 0 / 1 |
| 4 | 1 / 35 / 14 / 0 / 60.50 | 0 / 38 / 12 / 0 / 60.89 | 0 / 0 |

Across seeds, C2 recorded 205/250 strict successes and 28/250 violations in tuning, and 208/250 strict successes and 27/250 violations in confirmation. There were zero scored faults. During seed 3's confirmation, speculative layout 200097 hit a statistics readiness deadline and the existing prepared-server fallback recovered. It counted as one infrastructure fault. The selected config stayed C2. [Per-seed confirmation summary](../results/task13-11/confirmation-summary.json) · [Seed 3 worker fault journal](../results/task13-11/confirmation/worker-faults-seed-3.jsonl)

Seed 0 finished before the editor's live source changes caused seed 1's initial worker construction to fail on a schema mismatch. The traceback shows it failed in vector construction before any layout reset or policy action. The first attempt to mount a fixed snapshot also failed before container startup because the nested mount point was absent. The corrected snapshot used source from f9701f4, and the one-shot markers preserved seed 0's scored result while seeds 1–4 each completed. No scored seed was repeated. [Initial evaluator log](../results/task13-11/confirmation.log) · [Fixed-snapshot evaluator log](../results/task13-11/confirmation-resumed.log)

## Frozen PPO and environment settings

The selected checkpoint metadata records Stable-Baselines3 2.9.2 and PyTorch 2.15.0+cpu, with PPO MlpPolicy using distinct 64×64 actor and critic networks. Run eight isolated CPU vector workers, 125 rollout steps per worker (1,000 decisions per rollout), minibatches of 125 and ten optimization epochs. Learning rate is 0.0003, clip range 0.2, gamma 0.99, GAE lambda 0.95, entropy coefficient 0, value coefficient 0.5 and maximum gradient norm 0.5. Save paired model and VecNormalize checkpoints every 5,000 decisions with the optimizer, RNG and episode cursor. Train with observation and discounted-reward normalization. Freeze observation statistics and use raw rewards for deterministic evaluation. Keep each seed's normalization state paired with its model.

| Reward term | Frozen weight |
| --- | ---: |
| Progress | **2.0** |
| Goal | 5.0 |
| Physical collision | 5.0 |
| Restricted-zone entry | 4.0 |
| Flight boundary | 4.0 |
| Safety margin | 0.15 |
| Action change | 0.05 |
| Time | 0.01 |

Progress is signed distance reduction. Goal is a bonus. Collision, zone, boundary, proximity below the margin, action-change norm, and elapsed decisions incur penalties. The action is three finite normalized float32 components in [-1, 1]. Use **z_action_scale 0.25** before applying the **0.5** per-component normalized slew limit, convert the horizontal request to body coordinates using measured yaw, and scale by 0.5 m/s. Yaw-rate command is zero. Use 25 physics ticks of 4 ms per decision and exact paused-boundary evidence. Episodes terminate on a goal, contact, zone or flight-boundary event and truncate at the 30 s horizon. Infrastructure failures are identified and tracked separately from task outcomes.

The observation is a 36-component float32 vector. The first nine values are goal offset in world XYZ, measured world XYZ velocity, altitude, roll and pitch. Three nine-component threat slots each contain nearest-surface offset XYZ, relative velocity XYZ, time to closest approach, adjusted closest-approach clearance and a presence flag. Slots sort by absolute geometric clearance with identifier as the secondary key. Absent slots are zero-filled. The closest-approach horizon is 10 s, epsilon is 1e-12 and clearance margin is 0.15 m. These observation conventions and the environment's action and reward conventions remain advisor-unconfirmed.

Faults retain their reasons in the worker journal and stay outside task outcome counts. The existing 0.5% fault-budget percentage applies after 50 finished episode records per attempt. Startup and reset faults do not manufacture an episode in the denominator. The scheduler can resume a failed training replica once from its latest checkpoint. A second failure persists an incomplete replica and advances the schedule. Runtime recovery and approved adoption are recorded below.

Advisor-unconfirmed decisions include the post-hoc validity gate and tie-break, vertical scale, slew, every reward weight, threat ordering and closest-approach convention, simulator command and termination conventions, and the proposed curriculum. **The tuning and confirmation scope was S1 static only.** There is no measured tuning or generalization result here for the other families.

## Compute budget and proposed curriculum

For later equal-effort APF tuning, both tuning rounds used seven distinct configurations, five distinct training seeds, 24 completed replicas, 3.6 million completed decisions and 2,400 scored tuning episodes. Scheduler-accounted attempt wall time was about 14 h 15 min. Three interrupted attempts lacked closing timestamps, so that total excludes their unknown compute. Confirmation is separate from the tuning budget. [Budget audit](task13-10-tuning-results-round2.md)

Proposal for approval: start each of five matched seeds (0–4) from its C2 S1 checkpoint and its matching normalization state. Proceed through S2 narrow passage, S3 encounter, S4 side crossing, then S5 mixed obstacles. Use a new 100,000-decision increment per family per seed. At each stage boundary, run deterministic validation on a fixed 20-episode validation list for the current family and report strict outcomes, infrastructure faults and per-seed spread. Replay the previous stage's same list to check retention before advancing. Declare the validation seed lists and progression rule before launch. Keep X1 restricted zone as a separate 50,000-decision-per-seed branch with its own validation report and frozen S1 starting snapshots. Preserve the sealed test split.

| Proposed stage | Increment per seed | Five-seed decisions | Training wall estimate at 55–65 decisions/s |
| --- | ---: | ---: | ---: |
| S2 narrow passage | 100,000 | 500,000 | 2 h 08 min–2 h 32 min |
| S3 encounter | 100,000 | 500,000 | 2 h 08 min–2 h 32 min |
| S4 side crossing | 100,000 | 500,000 | 2 h 08 min–2 h 32 min |
| S5 mixed obstacles | 100,000 | 500,000 | 2 h 08 min–2 h 32 min |
| X1 separate branch | 50,000 | 250,000 | 1 h 04 min–1 h 16 min |
| Total | 450,000 | 2,250,000 | 9 h 37 min–11 h 22 min |

Ranges use aggregate throughput from eight workers and exclude validation, checkpointing and interruption overhead. Budget 900 validation episodes for four current-stage lists, four retention lists across the main progression, and one separate X1 list, each at 20 episodes per seed. Their wall time on the later families is unverified. No main training run has been started.

## Startup recovery verification

Enable **retry_startup=True** in the frozen configuration and give each run a persistent fault log and startup telemetry path. The option gives an assigned layout one fresh startup retry before the first policy action, using the already drawn layout spec and preserving the RNG cursor. An existing failed prepared-server handoff and its fresh fallback consume that allowance. A second error propagates. Each retry is recorded as a non-scored startup_retry event, and successful recovery still contributes an infrastructure fault to the vector budget. Legacy replay and the confirmation run use the prior setting. The vector request envelope covers the extra startup attempt while the native readiness and active-step deadlines retain their original values.

The offline verification paired 30 layouts across all six families using seeds 200020–200024. The retry arm launched a real server, injected a readiness failure after that startup and before the first policy action, cleaned up that server, and relaunched the same layout. The fixed action sequences matched **all 30** observations, rewards, exact timestamps, RNG cursors and terminal events with **0.0 m** maximum position deviation and zero maximum observation difference. Terminal cases were 23 physical contacts and seven restricted-zone entries. Goal, timeout and flight-boundary terminal equivalence were not exercised by these paired trajectories. [Equivalence results](../results/task13-11/startup-equivalence.json) · [Non-scored retry records](../results/task13-11/startup-faults.jsonl)

The probe recorded 90 startup attempts and 180 resource samples, with up to six overlapping startups. Of 60 successful startups, the median duration was 3.23 s and the maximum was 3.43 s. The four starts alone at launch had median 3.09 s, versus 3.23 s for 56 overlapping starts. Across 117 CPU samples at least 100 ms apart, WSL CPU busy time had median 24.9% and maximum 44.8%. Available memory never fell below 5.61 GiB. All 30 exceptions were deliberately injected. This modest overlap effect gives no evidence of qualifying messages arriving after the existing 12 s native deadline, so it did not trigger a longer native deadline. Performance under heavier production contention and the cause of the historical deadline misses remain unverified. [Telemetry summary](../results/task13-11/telemetry-summary.json) · [Raw telemetry](../results/task13-11/startup-telemetry.jsonl)

## Regression verification

Full discovery found 157 core tests and 106 benchmark tests. **258 passed** and five legacy tests that access sealed material were excluded. Both read-only integrations and all 15 Gazebo checks passed. The benchmark suite includes its bounded educational CartPole fixtures. No new training ran for the C2 policy, and the sealed test split was not opened. [Test log](../results/task13-11/tests.log)
