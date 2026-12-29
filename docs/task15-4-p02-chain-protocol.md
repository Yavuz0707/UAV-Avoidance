# Task 15.4 P02 chain protocol

**POST-HOC gate override, approved by the project owner.** Neither Track C variant passed its registered recommendation gate. For P02, only S2 seed 0 passed both required checkpoints. The owner authorized one fresh five-seed P02 chain despite the failed probe gate. The probe verdict, prior full chain, APF selection and safety-layer decisions remain on record. [Track C report](task15-3-track-c-probe-review.md) · [Frozen chain results](task13-23-full-chain-closing.md)

## Exact registered P02 definition

The following row is quoted verbatim from the Track C protocol. Its listed checkpoints describe the earlier probe.

> | Variant | Training decisions per replica | Training change | Deterministic TUNING checkpoints |
> | --- | ---: | --- | --- |
> | P02 | 150,000 | Original C2 reward with a fixed additional 50k of learning | 0, 25k, 50k, 75k, 100k, 150k |

P02 retains the original C2 reward, including progress 2.0 and contact/zone/boundary penalty magnitudes 5.0/4.0/4.0. It gives S2 and S5 fixed **150,000-decision** stage budgets. The frozen chain already used 150k for S5, so the only change to its training allocation is **+50k at S2 per seed**. The new chain starts from fresh PPO and VecNormalize for each S1 seed 0–4. Later stages inherit only that seed's own P02-chain predecessor checkpoint and its optimizer, VecNormalize and RNG state. The X1 branch starts from the same seed's P02-chain S1 150k checkpoint after S1–S5 complete. [Track C protocol](task15-0-improvement-round-protocol.md)

## Chain and evaluation schedule

Use eight offline CPU workers and sequential seeds. Preserve environment v3 with **0.55 m nominal start and goal**, the **42-value observation v2**, 4 ms physics ticks, the 0.25 vertical action scale, 0.5 slew, and frozen C2 PPO and reward settings. Training has no safety layer, APF or action filter. Use the existing seeded mixed sampler from the frozen chain. After S1, the current family has 50% weight and earlier families share the other 50% equally. Track C sampled the current family at 100% from fresh initializations. This chain evaluates transfer through the mixed curriculum.

| Stage | Training decisions per seed | Training mix | TUNING evaluation checkpoints |
| --- | ---: | --- | --- |
| S1 | 150,000 | 100% S1 | 50k, 150k |
| S2 | 150,000 | 50% S2, 50% S1 | 50k, 150k |
| S3 | 100,000 | 50% S3, 25% each S1 and S2 | 50k, 100k |
| S4 | 100,000 | 50% S4, one sixth each S1–S3 | 50k, 100k |
| S5 | 150,000 | 50% S5, 12.5% each S1–S4 | 50k, 150k |
| X1, separate branch | 50,000 | 50% X1, 50% S1 | 50k |

Evaluate deterministically on the same **20 fixed TUNING layouts, 200000–200019**, per family seen so far, with frozen observation normalization. X1 evaluates S1 and X1. Score only 50k and stage end, using one evaluation when those coincide. Preserve intermediate 5k checkpoints independently of evaluation. There are no 100k evaluations in the 150k stages in this schedule. Record per-seed and per-family strict goals, contact, zone and boundary endings, timeouts, lower-boundary share and retention using the frozen-chain table format. At stage end, flag **collapse** at ≤4/20 goals for each evaluated family and **non_solving** at ≥10/20 timeouts for the current family. The flags are descriptive. Stage budgets do not change with outcomes. CONFIRMATION and test layouts are excluded. [Frozen settings and action contract](task13-21-frozen-config-v3.md) · [Frozen chain schedule](task13-22-launch-record.md)

## Main PPO rule for a separately authorized sealed test

The earlier run is the **frozen chain** and stays intact. This run is the **P02 chain**. A seed solves a family at **≥10/20 strict goals at the end of that family's own training stage**, excluding retention rows at later stages. Use all five registered seeds per main family. The frozen chain's solve counts for S1–S5 are **5, 1, 5, 5, 0**.

P02 becomes main PPO for the sealed test only if **both** conditions hold.

1. Its combined number of seeds solving S2 and S5 is **strictly greater than 1 + 0**. A seed that solves both contributes once for each family.
2. Its number of seeds solving **each** of S1, S3 and S4 is at least **5, 5 and 5**, respectively.

Otherwise the frozen chain stays main. An unavailable main-family endpoint prevents demonstrating the conditions and cannot trigger promotion. The sealed test uses exactly **one** of the two chains, fixed by this TUNING rule before any test layout is opened. X1 is supplemental. The chain runner records the designation with the TUNING summary. It has no CONFIRMATION or test dispatch, and this launch does not authorize either.

## Effort ledger and proposed matching

This is a separate chain-development allocation of **3.50M planned training decisions** across 30 seed-stage runs, including 250k for X1, and **160 evaluation groups / 3,200 scored TUNING episodes**. The 300-decision horizon bounds scored evaluation work at **960,000 decisions**. The frozen vector evaluator can make extra simulator advances for padding and finished vector slots. Those advances and infrastructure retries do not create extra scored episodes. Log completed and repeated training decisions, checkpointed decisions, recorded evaluations, faults, and wall time separately.

The earlier search ledger is **6,000 scored TUNING cases each** for unwrapped APF and PPO tuning/probes. PPO already logged **5.4M tuning/probe training decisions**. The frozen chain separately used 3.25M training decisions and 3,800 scored TUNING episodes. The completed shared-layer search and sensitivity ledger remains **3,240** scored TUNING episodes. Keep the P02 allocation separate from all those totals.

The following matching budgets are proposals only. They match scored validation exposure and report training and computation as separate measures.

- **APF.** Up to **12 fixed shared coefficient sets** with 50 TUNING layouts in each of S1–S5 (**3,000 episodes**), plus X1 measurement on **four preregistered sets at 50 layouts each** (**200 descriptive episodes**). This would add **3,200** scored episodes. Report X1 separately so the unbalanced supplementary measurements do not favor some settings. The single shared coefficient set and frozen APF selection remain in effect.
- **Layer.** Up to **four fixed shared settings** on 20 matched TUNING layouts per family, all six families, using one APF and five PPO policies (**2,880 scored layer-on episodes**). Reserve the other **320** of the equal 3,200-case cap. Reuse matching saved off-arm outcomes if available, and explicitly register any missing reference cost before approving the design. Keep APF/PPO method weights equal and report PPO seed spread. No shared layer is currently selected.

Neither proposal is authorized to run. Existing APF and layer parameters and artifacts are preserved. At the registered planning rates of **55–85 training decisions/s** and **3.91 s per scored evaluation**, budget roughly **14.9–21.2 hours** for the P02 chain, with a **23-hour uninterrupted planning reserve** for simulator startup, checkpointing and evaluation overhead.

## Recovery and launch

The launcher archives the committed source, copies the existing immutable Gazebo runtime, pins the CPU image and verifies the original frozen-chain TUNING baseline. It binds the snapshot read-only and writes only to the new chain's results directory in a network-disabled detached container. Save atomic checkpoints every **5,000 decisions** with model, optimizer, VecNormalize, RNG, and layout cursor. Resume from the latest verified checkpoint and skip complete stages and evaluation groups. Existing completed results and original model files are never mounted for writing.

Use the Task 13.13 fault policy. Tolerate three counted infrastructure faults per attempt. Apply the 0.5% fault threshold only from episode 50 and above the absolute allowance. Enable one bounded retry of the same layout during startup before the first action. The scheduler retries a failed stage once from saved state, records a second failure, and blocks dependent stages. Every counted fault is logged separately from scored algorithm outcomes. Chart generation is outside the training process and cannot affect the exit code.

```bash
scripts/run_task15_4_p02_chain.sh --verify
scripts/status_task15_4_p02_chain.sh
scripts/run_task15_4_p02_chain.sh --stop
```

The unflagged launch command resumes a stopped run from the same snapshot. Logs, checkpoints, the TUNING designation and the launch manifest are under `results/task15-4-p02-chain/`. Launch verification checks once that the detached container is running and the first replica is logging.
