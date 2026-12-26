# Task 14.7 default sanity and offline regression evidence

The [protocol](task14-7-safety-layer-protocol.md) was committed at `5feb302715cfcaab0e67002ace76165710472d4a` before the first live case. The sanity ran from the read-only archive of that commit. It produced **120/120 unique scored episodes** on layouts 200000–200009, with **zero simulator faults or startup retries**. The sweep reuses all 120 as L00 data. The paired model and VecNormalize files were copied from the frozen PPO checkpoints and checked against their manifests. The archived files and their hashes are listed in the local launch record.

Each outcome cell shows strict goals / contacts / zone endings / boundaries / timeouts, out of ten.

| Family | APF C04 + L00 | PPO seed 0 + L00 |
| --- | --- | --- |
| S1 | 5 / 0 / 0 / 0 / 5 | 9 / 0 / 0 / 1 / 0 |
| S2 | 10 / 0 / 0 / 0 / 0 | 0 / 5 / 0 / 0 / 5 |
| S3 | 3 / 7 / 0 / 0 / 0 | 9 / 0 / 0 / 1 / 0 |
| S4 | 10 / 0 / 0 / 0 / 0 | 9 / 0 / 0 / 1 / 0 |
| S5 | 2 / 4 / 0 / 0 / 4 | 0 / 3 / 0 / 0 / 7 |
| X1 | 4 / 0 / 0 / 0 / 6 | 5 / 0 / 0 / 3 / 2 |

| Policy | Decisions | Interventions | Fallbacks | Mean layer | Mean Gazebo step |
| --- | ---: | ---: | ---: | ---: | ---: |
| APF C04 | 12,372 | 206 (1.67%) | 181 | 0.458 ms | 51.033 ms |
| PPO seed 0 | 10,918 | 3,030 (27.75%) | 2,031 | 0.558 ms | 50.871 ms |
| Combined | 23,290 | 3,236 (13.89%) | 2,212 | 0.505 ms | 50.957 ms |

The eight workers completed the 23,290 decisions in **222.97 wall seconds**, or **104.45 decisions/s** including job startup. Mean filter compute time was **0.99%** of mean Gazebo step wall time. Of 25 recorded violations, 22 (19 contacts and three boundaries) followed at least one intervention and 20 (19 contacts and one boundary) occurred on an intervention decision. All six flight-boundary outcomes were lateral. These temporal counts cannot establish that the layer caused or prevented a violation. The default run lacks matched layer-off outcomes. It supplies no selection, generalization, or real-world safety evidence.

The 120 compressed decision traces contain exactly 23,290 ordered records. Their intervention, fallback and compute-time totals agree with the episode journal. The pre-sweep episode journal SHA-256 is `049682724b2654deb657e0fe5fc489d12d2514b8243a0f3e9f471808f432765c`. [Sanity metrics](../results/task14-7-safety-sweep/L00/sanity.json) · [Snapshot record](../results/task14-7-safety-sweep/launch.json)

The full network-disabled regression suite passed **287 unit and benchmark tests** (152 core and 135 benchmark, including 11 focused safety tests), the live Gymnasium and Stable-Baselines3 checks and VecEnv reset/step check, **two Transport integration cases**, and **15 Gazebo regression checks**. Five sealed-layout tests and four tests that require a CartPole training fixture were skipped. Wall time was **89 seconds**. The suite left only the main development container running before sweep launch. [Test log](../results/task14-7-safety-sweep/tests.log)

The sweep reserves at least 45 minutes for the remaining 960 cases based on the measured default throughput. Timing can vary with policy outcomes and simulator load. Selection, the layer-removal comparison, CONFIRMATION and the sealed test split remain unverified at this point.
