# Task 13.4 headless X3 throughput

The [profiling runner](../tests/x3-throughput-profile.py) used Gazebo Sim 8.15.0 with DART, the stock X3 motor and controller settings, and disposable offline world copies. It checked the original 4 ms action/observation boundaries and compared each optimization with the seed-42 trajectory saved in Task 13.3. Existing Gazebo and Docker settings stayed in place. Raw measurements are in the [Task 13.4 evidence directory](../results/task13-4-IMOKGqpX/).

## Machine and limits

Windows reported an Intel Core i5-13500H with 12 physical cores and 16 logical CPUs and 16,802,775,040 bytes (15.65 GiB) of host RAM. Ubuntu WSL2 and the Docker containers exposed all 16 logical CPUs. WSL's virtual topology reports eight cores with two threads each. That guest topology does not identify which host performance or efficiency core runs a worker.

The WSL VM and Docker both reported 8,141,000,704 bytes (7.58 GiB) of total RAM. WSL swap was 2 GiB. No `.wslconfig` was present in the Windows user profile. The main container declared no CPU quota, pinning, or memory cap. Its effective CPU set was `0-15`, `cpu.max` was `max 100000`, and `memory.max` was `max`. These values leave the WSL VM's resource limits in effect. The tasks ran headless on CPU.

## Stock control loop breakdown

The stock profile measured 210 batches of 25 × 4 ms simulation steps. The runner followed the production call sequence and instrumented its service and subscriber waits. Durations are milliseconds. The p95 uses the nearest-rank definition.

| Component | Mean | Median | p95 |
| --- | ---: | ---: | ---: |
| Twist publish | 0.053 | 0.047 | 0.088 |
| Existing 25 ms delivery interval | 25.248 | 25.102 | 26.903 |
| World-control request and acknowledgment | 0.429 | 0.406 | 0.611 |
| Simulation and wait for qualifying paused statistics | 176.868 | 177.210 | 178.184 |
| Final iteration/time delta verification | 0.0015 | 0.0014 | 0.0020 |
| Pose wait and decode at the required boundary | 0.038 | 0.035 | 0.058 |
| Other Python work, measured as residual | 0.083 | 0.079 | 0.113 |
| Full decision | 202.720 | 202.969 | 204.019 |

Running the batch and waiting for the confirming statistics consumed about 87% of decision time. The combined wait includes the 100 ms paced simulation interval and scheduling until a qualifying statistics publication. It does not independently measure physics kernel CPU time. Gazebo 8.15.0 configures the world statistics publisher for 10 messages/s. The production adapter already uses persistent pose and statistics subscriptions. Pose waiting was below 0.06 ms at p95, so it is a low-priority optimization here. [Gazebo Sim 8.15.0 runner](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/SimulationRunner.cc)

## Measured optimizations

All four variants used the 4 ms step and preserved the 25 ms delivery interval, the paused iteration and timestamp checks, and the exact pose at each control boundary. The lean copy omitted the Sensors, UserCommands, and OdometryPublisher systems. It retained the physics, scene broadcaster, and the X3 motor and controller systems. The resulting interface is sufficient for these tests. Auxiliary services removed with those systems were outside the measured loop.

| World copy | Batches | Sim s / wall s | Exact seed-42 position trace |
| --- | ---: | ---: | --- |
| Stock, real-time factor 1 | 210 | 0.4933 | Yes, max deviation 0 m |
| Lean, real-time factor 1 | 75 | 0.4940 | Yes, max deviation 0 m |
| Stock plugins, uncapped real-time factor 0 | 75 | 1.0000 | Yes, max deviation 0 m |
| Lean and uncapped | 75 | 1.0007 | Yes, max deviation 0 m |

Removing the pace limit approximately doubled the 25-substep rate. Pruning the unused systems changed throughput by less than 0.2% in these runs. The 10 Hz statistics publication schedule still limits the verified one-instance decision loop. The measurements support retaining the exact checks and the delivery interval. A reduced stats or pose publication rate, removal of SceneBroadcaster, and a fast path with fewer checks were **not verified**.

## Batch size and physics ceiling

This sweep used the stock plugin set, no Twist resend or pose read inside the sweep, and one verified acknowledgment and paused iteration/time check per batch. Both copies used 4 ms physics. The shipped real-time factor of 1 capped pacing. At load time, 0 disables the update-period pacing in this Gazebo version.

| Physics substeps per request | Requests sampled | Sim time per request | Sim s / wall s, capped | Sim s / wall s, uncapped |
| ---: | ---: | ---: | ---: | ---: |
| 25 | 18 | 0.1 s | 0.4948 | 0.9932 |
| 100 | 8 | 0.4 s | 0.9836 | 3.9660 |
| 250 | 5 | 1.0 s | 0.9840 | 9.9442 |
| 1,000 | 3 | 4.0 s | 0.9846 | 14.9456 |
| 2,500 | 1 | 10.0 s | 0.9971 | 16.6383 |

The single 2,500-step request ran 10 simulated seconds in 10.029 s at the shipped pace and 0.601 s without the cap. The **16.64 sim s/wall s** result is a physics-dominated upper-bound proxy for the decision loop. It includes one request and the completion check. A continuous solver-only run without Transport is **not verified**. Larger batches amortize verification overhead by spacing actions farther apart, so the batch sweep cannot be used directly as the 10 Hz decision rate.

## Parallel scaling and budget

The scaling trials used the lean uncapped copy with the original 4 ms step and independent headless servers in private Transport partitions on the same network namespace. Each worker first replayed the same trajectory concurrently. A second probe published a forward input in one partition and zero in the others. The commanded X3 moved +0.230913 m along X. Every other X3 moved +0.000282 m, consistent with the zero-command control and below the 0.015 m isolation criterion. Each throughput window lasted at least 18 wall seconds.

| Instances | Aggregate sim s / wall s | Mean per instance | CPU per instance | Sampled peak RSS per instance | Isolation and reference |
| ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 0.9939 | 0.9939 | 16.1% | 196.3 MiB | 0 m deviation; single-instance reference |
| 2 | 1.9878 | 0.9941 | 15.0–15.1% | 195.5–196.1 MiB | Isolated, 0 m deviation |
| 3 | 2.9730 | 0.9944 | 15.9–16.0% | 196.6–196.8 MiB | Isolated, 0 m deviation |
| 4 | 3.9717 | 0.9943 | 16.0–16.5% | 196.4–197.2 MiB | Isolated, 0 m deviation |

CPU is the fraction of one logical CPU averaged over the window. RSS includes the Gazebo process group and its Python driver, with a sample every ten decisions. Shared mappings may be counted more than once across groups. Four instances were the fastest tested. More than four and sustained scaling with policy inference or learner updates are **not verified**.

| Workload | Stock single instance | Best measured, four lean uncapped instances |
| --- | ---: | ---: |
| Measured sim s / wall s | 0.4933 | 3.9717 |
| Extrapolated decisions per hour | 17,758 | 142,982 |
| Extrapolated 100,000 decisions | 5.63 h | 0.70 h |
| Extrapolated 500,000 decisions | 28.16 h | 3.50 h |
| Extrapolated 1,000,000 decisions | 56.31 h | 6.99 h |
| Extrapolated 2,500 × 30 s evaluation episodes | 42.23 h | 5.25 h |

The projection divides the aggregate measured throughput into the requested simulated work. It uses 0.1 simulated seconds per decision and omits episode resets and warmups, policy inference and updates, logging, and long-run resource effects. Treat the projected wall times as simulator-loop budgets.

## Physics step experiments on copies only

Each copy used the stock plugin set and real-time factor 1. The design held the warmup durations, 120 ms decision period, and 3 s forward window constant. The three cases used 30, 15, or 10 substeps per decision. The 120 ms cadence is divisible by all tested physics steps. The delay and apparent time constant use the same 5% and 63.2% crossings as Task 13.3.

| Physics step | Sim s / wall s | Gain vs. matched 4 ms | Delay | Apparent time constant | Steady X velocity | Altitude change | X displacement |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 ms | 0.5897 | Reference | 0.240 s | 0.376 s | 0.4588 m/s | −18.39 mm | 1.136752 m |
| 8 ms | 0.5784 | −1.92% | 0.241 s | 0.367 s | 0.4588 m/s | −17.97 mm | 1.138541 m |
| 12 ms | 0.5673 | −3.80% | 0.243 s | 0.357 s | 0.4588 m/s | −17.64 mm | 1.140298 m |

All 25 decisions per case completed. Minimum sampled altitude exceeded 0.427 m and all three servers exited with code 0, with no warnings or errors. The larger steps remained bounded for this short profile. Stability in other maneuvers and contacts, and throughput with larger steps and uncapped pacing, are **not verified**. The capped runs showed no throughput gain and changed the measured trajectory. The original 4 ms setting remains in place.

For the next simulator throughput assessment, retain the 4 ms step and the full boundary verification. Test an isolated, uncapped copy with four workers as the measured configuration, then check real workload overhead before using the budget. The pilot publishes the same seed-42 scripted controls in every worker. Training or evaluation with a policy in the loop is **not verified**.

## Reproduction

Run the profiling commands sequentially from the repository root in Ubuntu WSL with the existing CPU image. Each command starts a network-disabled container and writes only to a new evidence directory.

```bash
out=$(mktemp -d results/task13-4-XXXXXXXX)
profile() {
  docker run --rm --pull=never --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    --mount "type=bind,source=$PWD/$out,target=/evidence" -w /workspace \
    -e PYTHONPATH=/workspace/src -e GZ_IP=127.0.0.1 uav-avoidance-dev:task1 \
    timeout --kill-after=5s 150s /usr/bin/python3 -Bu tests/x3-throughput-profile.py "$@"
}
profile optimize --output /evidence/opt-stock.json
for variant in lean uncapped lean_uncapped; do
  profile optimize --variant "$variant" --batches 75 --output "/evidence/opt-$variant.json"
done
for variant in stock uncapped; do
  profile curve --variant "$variant" --output "/evidence/curve-$variant.json"
done
for instances in 1 2 3 4; do
  profile scale --variant lean_uncapped --instances "$instances" --output "/evidence/scale-$instances.json"
done
for step in 4 8 12; do
  profile physics --step-ms "$step" --output "/evidence/physics-$step.json"
done
```

From the recorded evidence directory, use `sha256sum -c SHA256SUMS` to check the original outputs of this task.

## Test and preservation results

The network-disabled Task 5 suite passed 115 core unit tests (108 existing and seven new), both read-only integration cases, and all 15 Gazebo regression checks. The benchmark suite discovered 77 tests and passed 73. Four CartPole checkpoint tests were skipped because they train PPO. This brings the no-training unit count to 188 passing tests. No learning environment, training run, or collision logic was added.

The 158 earlier experiment files, the 15 files from Task 13.3, and `scenarios/catalog.json` all retained their pre-task checksums. No source world or vehicle asset was modified.
