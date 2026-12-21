# Task 13.13 main training audit

The original Task 13.12 snapshot completed 24 of 25 stages. The audit loaded 454 checkpoint sets and verified all 1,362 component digests, stage provenance, timesteps, optimizer states and finite VecNormalize observations and returns. The completed stages account for 2,150,000 additional decisions. Seed 1 S5 recorded a valid 50k evaluation and stopped during the second half at 63,936 decisions. [Stage audit](../results/task13-13-closing/checkpoint-audit.json)

The original TUNING table contains 145 seed, stage, checkpoint and family rows, including the partial seed 1 S5 midpoint. It covers 2,900 valid episodes and zero scored faults. A blank lower-boundary share means there were zero boundary endings. Forgetting is the absolute change in strict success percentage points for an earlier family relative to that seed's own 100k checkpoint for the earlier family. For S1 the reference is the seed's frozen C2 final checkpoint, restricted to the exact same 20 tuning layouts. The only recorded end-stage non-solving flag is S3 seed 4. [Evaluation and forgetting table](../results/task13-13-closing/tuning-per-seed-family.csv)

## Fault evidence

The dump contains all 95 worker journal records. It includes 20 startup retries and five startup discards. Multiple stages can report the same underlying incident. The compact index records the logged layout, timestamp, stage, non-scored status and retry or discard evidence. [Raw worker journal](../results/task13-13-closing/worker-faults.jsonl) · [Fault index](../results/task13-13-closing/worker-fault-index.csv)

At 12:21:04 UTC on December 14, the prepared S4 Side Crossing layout 100383 hit a world-discovery timeout in seed 1's S5 training. A fresh same-layout startup recovered. The vector counted one infrastructure fault and aborted at 1/84 episodes. The original read-only snapshot applied 0.5% at 50 episodes with no absolute allowance. One fault in 84 episodes is 1.19%, above the old limit. The first abort for the same stage was 1/50 after a missing Twist subscriber on S3 layout 100028.

The recovery guard applies its percentage test after 50 episodes and allows three faults per attempt. A fourth fault can trigger the percentage guard. Every infrastructure fault still increments its original counter and retains its journal event. Trajectory verification compares the original guard on a runnable path against the fixed guard with one injected non-scored budget fault at an 84-episode baseline. The matched Gazebo layouts and actions compare exact observations, positions, timestamps, rewards and terminal events.

## Isolated rerun

The rerun starts from the original 0-decision S5 stage checkpoint, preserving its PPO model, optimizer, VecNormalize, RNG and per-worker episode cursor. The verified S4 predecessor supplies its provenance reference. The run uses a separate outputs directory and an immutable archive. It trains seed 1 for exactly 100,000 stage decisions with the original 50% S5 and 12.5% S1–S4 mixture, and evaluates only TUNING seeds 200000–200019 for all five families at 50k and 100k. There is one scheduled run. Starting an interrupted container resumes its latest saved 5k checkpoint. The launcher preserves the first attempt and its original results. Budget approximately 55 minutes, including ten evaluation batches. [Rerun launcher](../scripts/run_task13_13_s5.sh) · [Status](../scripts/status_task13_13_s5.sh)

## Verification

Three matched Gazebo trajectory pairs passed with exact equality, including terminal events and terminal timestamps. The gate tests reproduce the 1/84 abort under the archived predicate. The repaired predicate retains the same counters and allows that attempt to proceed. Full discovery found 157 core tests and 106 benchmark tests. **258 passed** and five sealed-material checks were excluded. Both read-only integrations and all 15 Gazebo checks passed. [Regression and pairwise trace log](../results/task13-13-closing/tests.log)
