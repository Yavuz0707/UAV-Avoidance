# Task 13.10 round-two tuning results

All 12 round-two replicas completed. Both the original and amended rules tie the four pooled candidates, C0, C2, C3 and C7. The confirmation subset remains closed pending approval of a tie-break.

## Artifact audit and interruptions

All 12 completion markers matched the plan. Each training summary recorded 150,000 decisions. The audit loaded 372 PPO, VecNormalize and resume checkpoint sets at 5,000-decision intervals, including archived sets, and verified 1,116 component hashes. PPO metadata matched the recorded timestep and training seed. Nonzero snapshots had optimizer state. VecNormalize enabled observation and discounted-return normalization and held finite statistics across 36 observation dimensions. All 48 tuning rows across both rounds contained 50 valid scored episodes on seeds 200000–200049. [Checkpoint audit](../results/task13-10-round2-closing/checkpoint-audit.json)

| Round-two replica | Recorded attempt start decisions | What the scheduler recorded |
| --- | --- | --- |
| C2 seed 2 | 0 → 10,000 | Automatic retry after one failed attempt |
| C2 seed 4 | 0 → 60,000 | Resume after a launcher interruption |
| C3 seed 3 | 0 → 55,000 → 65,000 | Resume after a launcher interruption, then one automatic retry |
| C7 seed 3 | 0 → 110,000 → 125,000 | Resume after a launcher interruption, then one automatic retry |

No other round-two replica had multiple training attempts. The logs do not establish why the launcher interruptions occurred. The three automatic retries followed budget aborts at 1/50 for C2 seed 2, 1/50 for C3 seed 3 and 3/56 for C7 seed 3.

## Worker fault journal

The raw combined dump contains all **61 journal records**, 10 from round one and 51 from round two, with original timestamps and reasons, and any retained Gazebo log tails. The CSV indexes every record by replica, UTC time, stage, logged layout and disposition. These are non-scored infrastructure records. Several stages can describe the same incident, so their counts should not be summed as independent failures. A vector-reset record can refer to the preceding layout or omit the layout ID, while the Gazebo startup record identifies the failing layout. The original C1 seed 0 and C2 seed 1 faults preceded durable journaling. Their underlying exceptions remain unverified. [Raw JSONL](../results/task13-10-round2-closing/worker-faults-rounds-1-2.jsonl) · [Readable CSV](../results/task13-10-round2-closing/worker-faults-index.csv)

| Stage for the X3 statistics deadline error | Round one | Round two | Total |
| --- | ---: | ---: | ---: |
| gazebo_startup | 3 | 9 | 12 |
| vector_prefetch | 1 | 7 | 8 |
| vector_reset | 1 | 2 | 3 |
| environment_prefetch | 1 | 7 | 8 |
| environment_reset | 1 | 2 | 3 |
| startup_retry | 0 | 7 | 7 |
| fault_budget | 0 | 3 | 3 |

The 17 total Gazebo startup records include 12 statistics deadline errors, four missing Twist subscriber errors and one world discovery timeout. Nine speculative retries were explicitly logged in round two, including seven statistics deadline errors. The first-round 200031 record has no recorded retry. A discard is consistent with that record, but its exact disposition remains unverified. All scored evaluation rows had zero episode faults despite these infrastructure events.

The statistics errors occurred in both train and validation, with some clustering during concurrent startup activity. For example, C7 seed 3 had two statistical startup errors 15 seconds apart and C2 seed 3 had two 109 seconds apart. There are no time-aligned CPU utilization, run-queue, memory pressure or I/O samples for these errors. Worker concurrency alone does not establish system load or a causal correlation. The 12-second X3 control limit was exceeded for a qualifying message in these starts. The logs do not establish whether the message would arrive with more time, or whether it was missing or failed the readiness predicate. The native initialization reply limit is 19 seconds and the vector reply limit is 25 seconds, so increasing only the inner deadline could move the timeout to another layer. [Gazebo startup](../src/uav_avoidance/environment_session.py) · [Native reply deadline](../src/uav_avoidance/environment_remote.py) · [Vector deadline](../src/uav_avoidance/environment_vec.py)

**Before main training**, test one bounded same-layout restart before the first action when a startup deadline is reached. Advance neither the episode seed nor its cursor. Require the usual exact startup boundary and pose checks before accepting the replacement. Start with the existing deadline and measure elapsed time to discovery, subscription and qualifying statistics, as well as host load and concurrent startup count. Trial a longer startup-only deadline only if those measurements show that otherwise-valid messages arrive late. Increase enclosing startup deadlines coherently while preserving the existing active-step deadlines. Accept a change only after matched fresh, prepared, injected-timeout/retry and candidate-deadline runs receive identical layout seeds and fixed actions and produce identical timestamps, positions, observations, rewards and terminal outcomes. Include the affected seeds and idle and contended runs. This equivalence was not established in this closing task. The recovery change is a proposal and remains a main-training prerequisite.

## Seed-level tuning scores

Cells report **violation % / strict success % / timeout count / lower-boundary count / mean decision latency in ms**. Each measured cell represents 50 evaluation episodes. C0, C2 and C3 pool five training seeds. C7 has three. C1, C4 and C5 are shown on their original two seeds for cross-round context. [Metrics CSV](../results/task13-10-round2-closing/pooled-tuning-metrics.csv)

### 100,000 decisions

| Config | Seed 0 | Seed 1 | Seed 2 | Seed 3 | Seed 4 |
| --- | --- | --- | --- | --- | --- |
| C0 | 8 / 42 / 25 / 3 / 58.93 | 2 / 6 / 46 / 0 / 58.11 | 2 / 96 / 1 / 0 / 63.45 | 18 / 32 / 25 / 7 / 61.93 | 12 / 54 / 17 / 0 / 62.05 |
| C1 | 2 / 44 / 27 / 0 / 59.21 | 2 / 6 / 46 / 0 / 56.27 | — | — | — |
| C2 | 6 / 90 / 2 / 2 / 60.85 | 2 / 94 / 2 / 0 / 63.19 | 70 / 24 / 3 / 34 / 65.35 | 62 / 38 / 0 / 25 / 66.19 | 14 / 74 / 6 / 4 / 62.14 |
| C3 | 12 / 88 / 0 / 6 / 60.70 | 52 / 38 / 5 / 25 / 62.67 | 4 / 84 / 6 / 1 / 63.63 | 18 / 64 / 9 / 6 / 65.00 | 72 / 28 / 0 / 36 / 58.88 |
| C4 | 100 / 0 / 0 / 0 / 61.52 | 100 / 0 / 0 / 0 / 70.68 | — | — | — |
| C5 | 4 / 0 / 48 / 0 / 57.63 | 14 / 64 / 11 / 4 / 65.45 | — | — | — |
| C7 | — | — | 42 / 58 / 0 / 0 / 64.24 | 0 / 0 / 50 / 0 / 55.77 | 12 / 48 / 20 / 6 / 59.51 |

### 150,000 decisions

| Config | Seed 0 | Seed 1 | Seed 2 | Seed 3 | Seed 4 |
| --- | --- | --- | --- | --- | --- |
| C0 | 30 / 70 / 0 / 13 / 62.60 | 2 / 2 / 48 / 0 / 55.40 | 42 / 54 / 2 / 20 / 62.05 | 36 / 64 / 0 / 17 / 68.48 | 2 / 90 / 4 / 0 / 63.58 |
| C1 | 2 / 78 / 10 / 0 / 63.00 | 2 / 2 / 48 / 0 / 55.86 | — | — | — |
| C2 | 14 / 86 / 0 / 6 / 72.23 | 6 / 90 / 2 / 2 / 62.43 | 2 / 96 / 1 / 0 / 63.74 | 32 / 68 / 0 / 11 / 68.64 | 2 / 70 / 14 / 0 / 60.50 |
| C3 | 2 / 92 / 3 / 0 / 64.23 | 8 / 92 / 0 / 0 / 62.38 | 10 / 90 / 0 / 0 / 61.40 | 12 / 70 / 9 / 5 / 61.86 | 16 / 84 / 0 / 6 / 63.11 |
| C4 | 100 / 0 / 0 / 0 / 62.35 | 100 / 0 / 0 / 0 / 69.42 | — | — | — |
| C5 | 2 / 0 / 49 / 0 / 58.68 | 2 / 78 / 10 / 0 / 64.41 | — | — | — |
| C7 | — | — | 38 / 62 / 0 / 0 / 65.42 | 0 / 18 / 41 / 0 / 53.72 | 6 / 82 / 6 / 3 / 60.45 |

### Seed ranges

| Config | 100k min–max | 150k min–max |
| --- | --- | --- |
| C0 | 2–18 / 6–96 / 1–46 / 0–7 / 58.11–63.45 | 2–42 / 2–90 / 0–48 / 0–20 / 55.40–68.48 |
| C1 | 2–2 / 6–44 / 27–46 / 0–0 / 56.27–59.21 | 2–2 / 2–78 / 10–48 / 0–0 / 55.86–63.00 |
| C2 | 2–70 / 24–94 / 0–6 / 0–34 / 60.85–66.19 | 2–32 / 68–96 / 0–14 / 0–11 / 60.50–72.23 |
| C3 | 4–72 / 28–88 / 0–9 / 1–36 / 58.88–65.00 | 2–16 / 70–92 / 0–9 / 0–6 / 61.40–64.23 |
| C4 | 100–100 / 0–0 / 0–0 / 0–0 / 61.52–70.68 | 100–100 / 0–0 / 0–0 / 0–0 / 62.35–69.42 |
| C5 | 4–14 / 0–64 / 11–48 / 0–4 / 57.63–65.45 | 2–2 / 0–78 / 10–49 / 0–0 / 58.68–64.41 |
| C7 | 0–42 / 0–58 / 0–50 / 0–6 / 55.77–64.24 | 0–38 / 18–82 / 0–41 / 0–3 / 53.72–65.42 |

## Registered and amended rankings

On the primary comparison, the **original ungated ranking ties C0, C2, C3 and C7**. The **amended gated ranking also ties C0, C2, C3 and C7**. All six within-group pairwise comparisons are ties across the ordered criteria. The observed difference in each compared mean was within the larger candidate seed range. The 100k scores are descriptive. The ≥50% timeout gate uses the 150k rows only.

| Config | Gate passes / planned seeds | Non-solving training seeds | Incomplete |
| --- | ---: | --- | ---: |
| C0 | 4/5 | 1 | 0 |
| C2 | 5/5 | — | 0 |
| C3 | 5/5 | — | 0 |
| C7 | 2/3 | 3 | 0 |
| C1 | 1/2 | 1 | 0 |
| C4 | 2/2 | — | 0 |
| C5 | 1/2 | 0 | 0 |

Including the historical configurations, the original ungated comparison ties C0, C1, C2, C3, C5 and C7 pairwise, and every one ranks ahead of C4 on violations. The amended comparison again places C4 below every other configuration. It additionally distinguishes C1 ahead of C5 on latency (63.00 vs 64.41 ms after gating). Each contributes one passing seed and zero observed spread. All other pairwise comparisons among the six tie. These ties are non-transitive, since C1 and C5 distinguish from each other and each ties C0. There is no unique winner under either comparison. The original round-one-only result remains [on record](task13-10-tuning-results.md).

**Proposed tie-break, pending approval.** First prefer the higher gate-pass fraction among tied configurations. For any remaining tie, compare common passing training seeds and count per-seed wins on the same ordered criteria, starting with violations. Keep a shared rank if paired wins still tie. Predeclare this rule before applying it and disclose that it was proposed after seeing both rounds. No confirmation seed was opened.

## Vertical scale

**Retain 0.25 as the advisor-unconfirmed default for subsequent planning.** The 0.50 setting is not distinguishable under the registered ranking. On matched fresh seeds 2–4, C0 at 0.25 recorded 104/150 strict successes and 6/150 timeouts, while C7 at 0.50 recorded 81/150 and 47/150. C0 recorded 37 lower-boundary endings, while C7 recorded three. C7 seed 2's 18 boundary endings at 150k were **all lateral**, with zero upper and zero lower endings. The corresponding 100k counts were 20 lateral, zero upper and zero lower. C7 seed 3 had zero boundary endings at both checkpoints. C7 seed 4 had six lower at 100k and three lower at 150k, with zero upper or lateral endings. C7 reduced lower-altitude endings in this comparison alongside higher timeout counts and a separate lateral failure mode. This is a planning recommendation from the observed sweep. It does not select a model for confirmation.

## Budget and test coverage

Round one used six configurations with two seeds and round two used four configurations with three seeds. Combined they used **seven distinct configurations, five distinct training seeds across the sweep, 24 completed replicas, 3.6 million completed decisions and 2,400 scored tuning episodes**, with eight workers per replica. Round one's scheduler recorded 6 h 13 min of attempt wall time. Round two recorded 7 h 55 min 38 s for attempts with completion events and 6 min 44 s for attempts with failure events. The combined scheduler-accounted attempt wall time is **14 h 15 min 23 s**. Three interrupted round-two attempts lack closing timestamps and add an unknown amount of compute. Some matched spans may include host stalls. Calendar elapsed time across both rounds was 5 days 19 h 33 min 34 s. These are separate wall-time measures for equal-effort APF accounting. Replayed decisions before checkpoint recovery are additional to the completed budget, with no exact total available.

Full test discovery found 261 cases. **252 passed**, with five legacy tests that access sealed material and four fixtures that perform CartPole training excluded. Both read-only integrations and all 15 Gazebo checks passed. No new policy training was performed. [Regression log](../results/task13-10-round2-closing/tests.log)
