# Task 15.2 approved APF tie-break and Track B closure

The owner-approved post-hoc tie-break was committed as `9230a2d1f3100bbe5ae5ad60672fbe158aa478f2` before opening CONFIRMATION. The mechanical replay verified the saved TUNING journals and kept the original eligible set and every strict pairwise comparison. The four recorded ties resolved at the first vote, lower violations across the five existing paired layout blocks.

| Original tied pair | First candidate wins | Second candidate wins | Blocks tied |
| --- | ---: | ---: | ---: |
| B04–B05 | 4 | 1 | 0 |
| B04–B07 | 4 | 0 | 1 |
| B05–B07 | 3 | 2 | 0 |
| B06–B07 | 3 | 2 | 0 |

The resulting order is **B01 → B03 → B04 → B05 → B06 → B07 → B08 → C04**. B02 remains ineligible. There is no remaining tie or cycle. The tie-break only resolves pairs below the leading candidate, and B01's registered comparisons were decided on latency after within-spread outcome comparisons. The selection is operational and does not establish an avoidance advantage. **B01** retains C04's coefficients except closing lookahead **1.10 s** and closing cap **0.55 m**. The selection and coefficient set were frozen before any dispatch and cannot be revised using CONFIRMATION. [Amendment](task15-0-improvement-round-protocol.md) · [Prior audit](task15-1-track-b-tie-review.md) · [Frozen TUNING selection and paired votes](../results/task15-2-track-b-closure/tuning-summary.json)

Track A retains **no layer selected**. L00 could appear as a **gate-failing reference** for PPO+layer and APF+layer only with separate owner approval. This task authorizes no such results.

## One-shot CONFIRMATION

B01 scored **300/300** unique cases, one for each family and each layout 200050–200099, with **zero faults or startup retries**. The audit matched 300 unique dispatch records to the 300 results. The pass used **61,422 decisions** and **512.29 wall seconds**. C04's comparison comes from the original saved confirmation on those same cases.

Each cell lists **strict goals / contacts / zones / boundaries / timeouts**.

| Family | B01 tuning | B01 confirmation | C04 tuning | C04 confirmation |
| --- | --- | --- | --- | --- |
| S1 | 28/0/0/0/22 | 31/0/0/0/19 | 29/0/0/0/21 | 32/0/0/0/18 |
| S2 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 |
| S3 | 16/34/0/0/0 | 16/34/0/0/0 | 15/35/0/0/0 | 16/34/0/0/0 |
| S4 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 | 50/0/0/0/0 |
| S5 | 16/24/0/0/10 | 10/25/0/0/15 | 22/18/0/0/10 | 16/20/0/0/14 |
| X1 | 20/0/0/0/30 | 20/0/0/0/30 | 20/0/0/0/30 | 20/0/0/0/30 |
| **Pooled** | 180/58/0/0/62 | 177/59/0/0/64 | 186/53/0/0/61 | 184/54/0/0/62 |

Against C04 on the identical confirmation layouts, B01 changed one S1 goal to a timeout, six S5 goals to contacts, and one S5 contact to a timeout. The other paired outcomes agreed. B01 met the descriptive collapse threshold on S5 with 10/50 strict goals and the supplemental X1 timeout threshold with 30/50 timeouts. Both results remain on record and the frozen selection remains B01. [B01 confirmation](../results/task15-2-track-b-closure/confirmation/summary.json) · [C04 historical confirmation](../results/task14-6-apf-selected/confirmation/summary.json) · [Paired comparison](../results/task15-2-track-b-closure/comparison.json)

## Effort ledger and Track C continuation

| Allocation | Scored cases | Simulator decisions | Recovered startup retries |
| --- | ---: | ---: | ---: |
| A shared-layer TUNING, including APF sensitivity | 2,160 | 422,244 | 1 |
| B new unwrapped APF TUNING | 2,400 | 479,370 | 11 |
| B B01 CONFIRMATION | 300 | 61,422 | 0 |
| C04 CONFIRMATION, historical reference | 300 | 61,145 | 0 |
| C before resuming | 0 | 0 | 0 |

The tie-break used existing evidence and added zero scored TUNING cases. Reused C04 TUNING rows were counted in their original allocation. Cumulative scored TUNING counts remain **3,240 for the shared layer** and **6,000 for the unwrapped APF policy search**. Confirmation uses its own ledger. [Machine-readable effort ledger](../results/task15-2-track-b-closure/effort-ledger.json)

The Track C launcher resumes only C, without reprocessing A or B. It mounts the original Task 15.0 immutable snapshot from `results/task15-0-improvement/launch.json` and invokes its existing `run_c()` with no variant, family, seed, reward, checkpoint or fault-policy change. The original pause record is archived before the live phase advances. C writes to the existing evidence directory. P01 and P02 retain their registered budgets of **1,000,000 combined training decisions and 2,400 scored TUNING episodes**. The uninterrupted planning reserve is **7 h 30 min**. Full-chain adoption requires separate approval.

```bash
scripts/run_task15_2_track_c.sh --verify
scripts/run_task15_2_track_c.sh --status
scripts/run_task15_2_track_c.sh --stop
```

The test split remains sealed. Post-confirmation test performance, independent timing comparability and Track C outcomes remain unverified at this closure.
