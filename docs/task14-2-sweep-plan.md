# Task 14.2 approved APF TUNING sweep

The registered Task 14.1 protocol governs this launch. Each row specifies one shared coefficient set for all six families. Every field omitted from a row retains its default. [Registered protocol](task14-1-apf-tuning-protocol.md)

| ID | Only override from the registered default |
| --- | --- |
| C00 | Default |
| C01 | attraction_gain = 0.45 |
| C02 | attraction_gain = 1.30 |
| C03 | attraction_limit = 0.55 |
| C04 | attraction_limit = 1.00 |
| C05 | velocity_damping = 0 |
| C06 | velocity_damping = 0.70 |
| C07 | repulsion_gain = 0.55 |
| C08 | repulsion_gain = 1.65 |
| C09 | influence_m = 0.50 |
| C10 | influence_m = 1.20 |
| C11 | closing_lookahead_s = 0 |
| C12 | closing_lookahead_s = 1.40 |
| C13 | zone_multiplier = 1.00 |
| C14 | zone_multiplier = 1.80 |
| C15 | altitude_gain = 0.30 |
| C16 | altitude_gain = 1.25 |
| C17 | gap_gain = 0.40 |
| C18 | gap_gain = 1.40 |
| C19 | escape_mode = tangent |
| C20 | escape_mode = seeded |

Screen the fixed ID order on **200000–200019** in S1–S5 and X1. The screen consumes at most **2,520 scored episodes**, including 60 default cases reused once from verified Task 14.1 evidence with identical policy, simulator assets, runner defaults and measurement. The six-candidate maximum expansion adds **200020–200049**, for up to **1,080 further episodes** and **3,600 total**. Each deterministic candidate, family and layout has one scored outcome.

Rank by lower violations, higher strict success, then lower active-decision latency. The five paired layout blocks use seed modulo five and equal family weights, with the registered larger-range tie threshold. Record ties or unresolved comparisons. If the finalist cutoff is unresolved, record candidates strictly above it and pause the expansion. The full 50-layout validity gate excludes incomplete candidates and candidates with **≥50% timeouts** or **≤20% strict success** in any family. A shared final rank or all-ineligible result leaves selection pending. This launch covers TUNING only. Confirmation requires separate approval.

Use the same timeout, command limits and frozen v3/observation-v2 contract as the registered sanity run. Use eight independently scheduled workers. Enable same-layout startup retry and log each infrastructure failure. Retry an invalid episode once. Maintain the Task 13.13 per-attempt fault budget of **0.5% after 50 episodes and more than three faults**, and resume the affected candidate once if the budget interrupts it. Atomic stage summaries and per-episode durable journals preserve progress and successful scores on restart.

At the measured mean default length of about 232 decisions and **130 decisions/s**, the maximum remaining allocation after the 60 reused cases is about **1 h 45 min** at similar episode lengths. A 300-decision average would take about **2 h 16 min** before overhead. Use **2 h 30 min** as the planning reserve. A cutoff pause can finish the current container earlier and leave expansion pending.

The launcher archives the exact committed source, the pinned image and the offline runtime at `/home/yavuz/.local/state/uav-avoidance/task14-2/snapshot`. All run outputs and provenance are under `results/task14-2-apf-sweep/`. The container uses the snapshot read-only with networking disabled. Chart rendering is outside the launcher.

```bash
bash scripts/run_task14_2_apf_sweep.sh --verify
bash scripts/status_task14_2_apf_sweep.sh
bash scripts/run_task14_2_apf_sweep.sh --stop
```

Run the launch script without arguments to resume from existing checkpoints.
