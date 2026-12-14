# Task 13.12 main PPO training plan

Registered before launch on December 14, 2026 Istanbul time. The amendments and frozen settings remain advisor-unconfirmed. Use Task 13.11's frozen C2 settings, eight CPU workers, prepared servers, the verified same-layout startup retry, the existing fault budget and fault journaling. Each of seeds 0–4 initializes from its own 150,000-decision C2 PPO model, optimizer, VecNormalize statistics, RNG state and episode cursor. Freeze normalization during deterministic evaluation. Retain the original action and reward contracts. Training uses the unwrapped environment. The evaluation-time action filter for the later safety study is outside this protocol. [Frozen settings](task13-11-frozen-config.md)

## Curriculum and assessment

Run each seed's S2 → S3 → S4 → S5 chain in order, completing or exhausting one seed's chain before moving to the next. Each stage has a fixed 100,000-decision increment. Sample layouts through the seeded family-weight hook.

| Stage | Current family | Current weight | Earlier families and weights |
| --- | --- | ---: | --- |
| S2 | Narrow passage | 50% | S1 at 50% |
| S3 | Encounter | 50% | S1 and S2 at 25% each |
| S4 | Side crossing | 50% | S1 through S3 at 1/6 each |
| S5 | Multiple obstacles | 50% | S1 through S4 at 12.5% each |

At 50,000 and 100,000 stage decisions, persist the atomic checkpoint and evaluate on 20 fixed layouts per family seen in that chain so far. Each family's validation IDs are exactly 200000–200019, within its TUNING interval 200000–200049. The evaluator pins each assigned validation layout for preparation, resets, and recovery. Deterministic actions use the matching checkpoint's frozen observation statistics. Confirmation and sealed test layouts are outside the run. Flag a seed **non-solving** if at least half of its valid current-family episodes time out at stage end. It still progresses on schedule. Report scoring faults separately and leave a non-solving classification unavailable if the scored denominator is empty.

After processing all chain seeds, run an independent X1 branch for each seed from the same frozen S1 starting checkpoint. X1 trains for 50,000 additional decisions, with a 50/50 mix of X1 and its only predecessor, S1. At 50,000, evaluate both families on the same fixed tuning IDs, with the same X1 timeout rule. APF remains outside this experiment.

## Checkpoints, snapshot and schedule

Checkpoints are written every 5,000 stage decisions, with optimizer, normalization, RNG, per-worker seed counters, assigned layout identities, stage identity, and family weights. The stage counter starts at zero when transferring a previous model. Each stage's predecessor is recorded by model digest. At the midpoint, the checkpoint closes the training workers before the evaluation workers start. A stage transition or resume starts the next episode per worker from its stored cursor, so incomplete episodes are abandoned. The weights, optimizer and normalization are carried forward. Resume completed evaluations by their stage checkpoint and family. A failed stage gets one checkpoint retry. A second failure is preserved and blocks only the later stages that need that predecessor. Other seeds and the independent X1 branch proceed.

The launcher archives the committed source, copies the five digest-verified starting checkpoints and offline runtime into a workspace-external snapshot, strips write permissions and binds the snapshot read-only. The source commit, actual snapshot path, image identifier and starting-model hashes are stored in results/task13-12-main/launch.json. A restart uses that same snapshot. Results and logs use a distinct writable bind mount. Reporting uses JSONL and logs with no chart dependency.

The full budget is **2,250,000 additional decisions**, **25 stages**, and **3,000 tuning episodes** in 150 validation batches. The training-only range is about **9 h 37 min to 11 h 22 min** at 55–65 decisions/s. Allow up to five hours for the validation batches at a conservative two minutes each, plus a checkpointing and restart reserve. The launch estimate is **17 hours**. Actual later-family runtime is unmeasured. The effect of the curriculum is evaluated at the fixed checkpoints, with no budget extensions or reselection.

~~~bash
bash scripts/run_task13_12_main.sh
bash scripts/status_task13_12_main.sh
bash scripts/run_task13_12_main.sh --stop
~~~
