# Task 13.16 observation contract v2

**Advisor-informed.** The verbal direction was “proceed in the most suitable way.” The design choices, validation criteria, retraining proposal and comparison protocol below are advisor-informed. The verbal direction did not specify a schema, numeric threshold or training budget.

## Design

Task 13.15 found two exact aliases in the 36-value observation. In S2, changing the opening center and width left the observation unchanged at a sampled pose. In S5, an identical stationary solid and zone produced the same record. On the 50 TUNING layouts, the route-aware Task 13.7 witness solved 50 per family and straight solved 20 per family. The saved PPO policies scored 64/250 for S2 and 13/250 for S5. These results motivated an information change. Its effect on a learned policy remains a training hypothesis. [Task 13.15 diagnosis](task13-15-collapse-diagnosis.md)

| Design | Dimension | Trade-off |
| --- | ---: | --- |
| Appended zone flags and explicit passage fields, implemented | **42 (+6)** | The unchanged 36-value prefix retains the original binary masks and lets parity checks project v2 directly onto v1. Three extra flags are aligned to the sorted slots. Three more fields carry passage geometry. |
| Category-coded presence and explicit passage fields | **39 (+3)** | Replace each slot's presence scalar with 0 absent, 1 physical or 2 zone. This is smaller and still supports three threats. Every legacy mask consumer would need to reinterpret the field, and v1 would no longer be an exact prefix. |

Use `EnvironmentConfig(..., observation_version="v2")` for the observation-only variant. The dataclass default is v1. The isolated vector wrapper derives its space from the same config. In both versions all values are `float32`. The first 36 values keep their field layout, units and order, including the three nine-value threat slots. No fourth threat is introduced.

| Zero-based indices | Fields | Mask and interpretation |
| --- | --- | --- |
| 0–35 | V1 ego/goal block and three threat records | Existing binary presence flags at 17, 26 and 35. Threats sort by absolute surface clearance, with identifier deciding a tie. |
| 36–38 | One zone flag per sorted threat slot | 1 for a virtual restricted zone. 0 for physical geometry, including a mover, or for padding. Use the original presence bit to distinguish a physical threat from padding. |
| 39–41 | Passage center `dx`, center `dy`, inner width, all in metres | XY is the world-frame center offset from the model origin. Center X is the shared X of the parallel walls. Center Y is midway between their inner faces and width is their separation along Y. Positive width denotes a present opening. All three values are zero outside S2. |

The gap is the actual geometric opening before body-radius padding. This metadata applies to S2's aligned wall fixture. It conveys neither a recommended route nor a guarantee that the opening is traversable. The zone flag describes semantics and preserves motion, clearance and CPA behavior. There is no new obstacle-height field. For some approach poses the nearest surface still does not reveal an obstacle's top.

The six floats add 24 bytes per observation, a 16.7% increase in nominal observation storage. The frozen PPO architecture has separate 64-unit first layers for actor and critic, so their combined input layers would gain **768 weights**. The observation normalizer also needs means and variances for six additional features. Existing 36-feature checkpoints and normalization state remain usable with v1. V2 needs newly trained, shape-matched checkpoints and normalization. Learning quality, memory overhead and training throughput for v2 have yet to be measured. The current training launchers still select the default v1.

## Retraining proposal for later approval

1. **Short probe.** Rebuild the v2 S1 initialization for training seeds 0 and 1 at 150k decisions each, starting with new v2 model and normalization state. From each seed's own S1 state, branch separately into S2 and S5. Run 100k decisions per branch with the frozen C2 settings and the same action and physics limits. This costs 400k probe decisions plus 300k for the two initializations, about **3.0–3.5 hours of training** at the previous 55–65 decisions/s, before validation. Report checkpoints at 50k and 100k on the same 50 TUNING layouts, 200000–200049.
2. **Predeclared gate.** At 100k, require at least **25/50 strict successes for each seed in each family**, with neither strict-success counts falling below their corresponding Task 13.15 values nor total contact, boundary and zone endings exceeding those values. This means the S2 seed 1 floor is 33/50. Report the full failure breakdown and every seed. If any gate fails, pause and review before approving the full chain. The S5 branch starts directly from S1, while the historical S5 runs followed S2–S4. The historical comparison is descriptive. A later attribution study would require matched v1 branches under the same curriculum and budget.
3. **Full chain.** Keep the initial stage budget at **100k decisions per seed** for S2–S5, using the same five matched training seeds and prior staged family weights. With fresh 150k S1 initialization per seed, that is 2.75 million decisions, approximately **11.8–13.9 training hours** before validation. The same frozen v2 S1 artifacts for seeds 0 and 1 can be reused if their configuration matches. Keep retention evaluation after each stage. Consider 150k only as a separately approved, matched budget ablation if the short probe indicates persistent improvement through 100k. An added 50k across five seeds costs 250k decisions per affected stage, approximately **1.1–1.3 training hours** before validation.
4. **Vertical curriculum.** Keep vertical scaling and altitude bounds fixed for the v2 comparison. A separate later curriculum ablation could progress from shorter to taller physical fixtures while keeping lateral routes available. Predetermine clearance criteria and audit altitude over the body-padded obstacle footprint. Compare a matched run without that curriculum to distinguish vertical practice from the observation effect. The observed absence of flyovers in Task 13.15 alone cannot identify an insufficient action range or a reward defect.
5. **Later fair APF comparison.** Give APF the same v2 records at the same timestamps, including the aligned zone flags, passage offsets, width and masks. Use the same action interface and limits, tuning layouts, episode scoring and held-back evaluation policy. Raw SI features for APF and a fitted normalization transformation for PPO carry the same input information. Exclude oracle waypoints and hidden collision geometry from both algorithm inputs. Match the additional PPO configuration search and tuning effort in the APF budget on top of the previously recorded tuning effort. Log wall time, evaluated configurations, simulator decisions and tuning episodes for both methods. No APF work was run here.

These are proposed protocols. No confirmation or test layouts are allocated to the gate. Success on the short probe would support expanding verification on TUNING layouts, with generalization still to be measured.

## Offline verification

The eight-worker, network-disabled run compared **120 v1/v2 pairs** in **302.52 s**. Each of the five main families and supplementary X1 used TUNING seeds **200000–200009**, with one altitude-hold witness pair and one straight pair per seed. Both arms used the same Task 13.7 reference functions through the Gym environment. The harness mapped their body-frame requests into normalized actions with inverse yaw, unit vertical scaling and full per-step slew in the reference-only config. The maximum mapped twist error versus the original reference request was **2.10 × 10⁻⁸ m/s**, from the float32 action interface. The runtime defaults and scene physics stayed the same. The witness has its original layout-derived route for this equivalence test.

| Family | Witness strict goals, each arm | Straight strict goals, each arm | Straight collisions | Straight zone endings |
| --- | ---: | ---: | ---: | ---: |
| S1 static | 10/10 | 4/10 | 6 | 0 |
| S2 narrow passage | 10/10 | 4/10 | 6 | 0 |
| S3 encounter | 10/10 | 3/10 | 7 | 0 |
| S4 side crossing | 10/10 | 4/10 | 6 | 0 |
| S5 multiple threats | 10/10 | 4/10 | 3 | 3 |
| X1 restricted zone | 10/10 | 4/10 | 0 | 6 |

Maximum paired position deviation was **0.0 m** across **395,895 matched poses** including resets. The 15,831 matched decisions had identical proposed and applied actions, timestamps, rewards and end flags. The physics tick records matched, including collision pairs and mover poses. The 36-value v1 observation prefix, reset records, complete terminal event records and outcome metrics also matched exactly. There were zero startup retries and zero discarded cases. This run observed goals, physical collisions and zone endings. It did not exercise flight-boundary or timeout terminal equivalence, and it does not measure v2 learning. [Per-pair evidence](../results/task13-16-observation-v2/equivalence.json) · [Run log](../results/task13-16-observation-v2/equivalence.log)

The existing CPA test passed all eight cases, with its original source intact. Nine added tests cover the two aliases, independent center and width changes, slot ordering and masking, nonfinite and malformed inputs, v1 compatibility, and Gymnasium checks using a deterministic tick fixture. Both live Gymnasium and Stable-Baselines3 environment checkers passed on S2 TUNING layout 200000, and one real isolated vector worker reset and stepped with shape `(1, 42)`. Gymnasium warned about the existing infinite observation bounds. Core and benchmark discovery passed **263 tests** of 272 found. Skips were five sealed-layout cases and the four tests whose shared CartPole class setup trains a checkpoint. A guard prevented that setup from running. Both offline Gazebo Transport integration cases and all **15 Gazebo regression checks** passed. [Test log](../results/task13-16-observation-v2/tests.log) · [Live interface log](../results/task13-16-observation-v2/interfaces.txt)

No training, APF implementation or evaluation, confirmation layouts or sealed test layouts were used. Generalization, learning improvements, v2 production training throughput, larger curricula and runtime parity on other configurations remain unverified.

### Reproduction

From the repo root in WSL, use the existing image and Task 13.9 offline wheel and ledger runtime. Set `out` to a fresh directory for a repeat because the equivalence command opens its target exclusively.

```bash
out="$PWD/results/task13-16-replay"
runtime="$PWD/results/task13-9-detached/runtime"
mkdir -p "$out"
run() {
  docker run --rm --network none --init --pull never \
    --user "$(id -u):$(id -g)" -v "$PWD:/workspace:ro" -v "$out:/evidence" \
    -v "$runtime/site-packages:/rl:ro" \
    -v "$runtime/libfunctional-ledger.so:/plugin.so:ro" \
    -e PYTHONPATH=/workspace/src:/workspace/tests:/rl -e GZ_IP=127.0.0.1 \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -w /workspace uav-avoidance-dev:task1 "$@"
}
run /usr/bin/python3 -B tests/task13-16-observation-equivalence.py \
  --workers 8 --output /evidence/equivalence.json
run /usr/bin/python3 -B tests/task13-16-unit-checks.py --live-interfaces
run bash -ec '
  /usr/bin/python3 -B tests/task13-16-unit-checks.py
  for world in empty civilian_demo; do
    timeout --kill-after=5s 30s /usr/bin/python3 -B tests/gazebo-transport-integration.py "$world"
  done
  /usr/bin/python3 -B tests/gazebo-regression.py
'
```
