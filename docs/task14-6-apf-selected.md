# Task 14.6 APF selection and one-shot confirmation

The main-five validity amendment was committed as `906473f` before opening any confirmation layout. It is post-hoc because the finalist TUNING results were already known. The original outcome remains `finished_no_eligible` under the six-family gate. The amended selection was computed from the same saved TUNING episodes. X1 remains separately scored and flagged. [Registered amendment](task14-1-apf-tuning-protocol.md) · [Original closure](task14-5-apf-final.md)

## Saved TUNING gate results

Each finalist supplied 300 episodes. The 50-layout thresholds stay at **at least 25 timeouts** for non_solving and **at most 10 strict successes** for collapse. In the failure columns, T denotes non_solving and C denotes collapse.

| Finalist | Original gate, S1–S5 and X1 | Amended gate, S1–S5 | X1 supplemental flags |
| --- | --- | --- | --- |
| C08 | Fail, T in S1, S2 and X1 | Fail, T in S1 and S2 | T, 30 timeouts, 20 goals |
| C03 | Fail, T and C in all six | Fail, T and C in all five main families | T and C, 47 timeouts, 3 goals |
| C06 | Fail, T in S1 and X1 | Fail, T in S1 | T, 30 timeouts, 20 goals |
| C10 | Fail, T in S1, S2 and X1 | Fail, T in S1 and S2 | T, 30 timeouts, 20 goals |
| C04 | Fail, T in X1 | **Pass** | T, 30 timeouts, 20 goals |
| C12 | Fail, T in S1 and X1 | Fail, T in S1 | T, 30 timeouts, 20 goals |

C04 was the only eligible finalist. It was selected mechanically at the amended TUNING gate, so no pairwise ranking or tie-break was needed. It uses the registered APF default with `attraction_limit=1.0` across all six families. The decision and complete coefficient set were saved before confirmation. The confirmation dispatcher records each layout's dispatch durably. [Frozen selection and gate audit](../results/task14-6-apf-selected/tuning-summary.json)
## Confirmation comparison

The frozen C04 confirmation pass scored **300/300** cases in **542.39 wall seconds**. It recorded 0 recovered startup retries and 0 unscored results. The dispatch journal contained 300 unique family-layout identifiers. The selection stayed fixed.

Each outcome cell shows **strict goals / contacts / zone endings / boundary endings / timeouts**, in that order. The flags use the same 50-layout thresholds as TUNING and are reported descriptively on confirmation.

| Family | TUNING, 200000–200049 | CONFIRMATION, 200050–200099 | Confirmation flags |
| --- | --- | --- | --- |
| s1_static | 29 / 0 / 0 / 0 / 21 | 32 / 0 / 0 / 0 / 18 | None |
| s2_narrow_passage | 50 / 0 / 0 / 0 / 0 | 50 / 0 / 0 / 0 / 0 | None |
| s3_encounter | 15 / 35 / 0 / 0 / 0 | 16 / 34 / 0 / 0 / 0 | None |
| s4_side_crossing | 50 / 0 / 0 / 0 / 0 | 50 / 0 / 0 / 0 / 0 | None |
| s5_multiple_threat | 22 / 18 / 0 / 0 / 10 | 16 / 20 / 0 / 0 / 14 | None |
| x1_restricted_zone | 20 / 0 / 0 / 0 / 30 | 20 / 0 / 0 / 0 / 30 | non_solving |

The confirmation results are kept in the effort ledger separately from tuning. They do not modify the gate decision or the frozen choice. No test layouts were evaluated.

## APF effort ledger

| Scope | Configurations | Scored episodes | Simulator decisions |
| --- | ---: | ---: | ---: |
| APF completed TUNING allocation | 21 | 3,600 | 853,086 |
| APF confirmation, selection held fixed | 1 | 300 | 61,145 |
| PPO tuning and probe reference allocation | Historical ledger | 3,600 | 4.4M training decisions |

APF TUNING retained its published screening and finalist worker accounting of 16.58 h, excluding historical timings unavailable for 60 reused cases. Confirmation added 1.19 worker-hours. The main-five gate amendment used saved TUNING records and consumed zero new tuning episodes. APF simulator decisions and PPO learning decisions are separate effort measures. The comparison uses the already registered episode allocation.

Held-out evidence is limited to this one confirmation pass and the frozen APF configuration. The original six-family eligibility result stays on record. Behavior on the sealed test split, real aircraft and a shared safety layer remains unverified.

[Per-family outcome comparison](../results/task14-6-apf-selected/tuning-confirmation.csv) · [Updated effort ledger](../results/task14-6-apf-selected/effort-ledger.json) · [One-shot confirmation summary](../results/task14-6-apf-selected/confirmation/summary.json) · [Unique episode evidence](../results/task14-6-apf-selected/confirmation-episodes.csv)

The post-commit offline suite passed **276 unit and benchmark tests, two Transport integrations and 15 Gazebo regressions** in 33 seconds. Five sealed-layout cases and four tests with a CartPole training fixture were skipped. [Test log](../results/task14-6-apf-selected/tests.log)
