#!/usr/bin/env python3
"""Measure verified Gazebo boundaries, isolated scaling, and synthetic rollout load."""

import argparse
import json
import math
import multiprocessing
from multiprocessing.connection import Client
import os
from pathlib import Path
import runpy
import statistics
import struct
import time
import traceback
from xml.etree import ElementTree as ET

from uav_avoidance.adapters.x3_control import X3Control
from uav_avoidance.errors import DataUnavailableError, ReadTimeoutError

PREVIOUS = runpy.run_path(str(Path(__file__).with_name("x3-throughput-profile.py")))
TASK13 = PREVIOUS["TASK13"]
ZERO = PREVIOUS["ZERO"]
FORWARD = PREVIOUS["FORWARD"]
REFERENCE = Path("results/task13-3-jWjoUREk")
SETTINGS = "lean_uncapped"
OBSERVATION = struct.Struct("20f")
ACTION = struct.Struct("4f")


def position_row(observation):
    return TASK13["snapshot"](observation)


def observation_vector(pose):
    velocity = pose["velocity_world_mps"] or (0., 0., 0.)
    return (*pose["position_m"], *pose["orientation_xyzw"], *velocity, pose["yaw_rad"], 0., *([0.] * 8))


def command_from(client, pose):
    client.send_bytes(OBSERVATION.pack(*observation_vector(pose)))
    if not client.poll(5):
        raise TimeoutError("Synthetic policy server did not reply")
    return ACTION.unpack(client.recv_bytes(ACTION.size))


def server(variant=SETTINGS, state_hertz=None):
    if state_hertz is None:
        return PREVIOUS["server"](variant)

    def configure(path):
        PREVIOUS["edit_copy"](path, variant)
        tree = ET.parse(path)
        broadcaster = tree.find("./world/plugin[@filename='gz-sim-scene-broadcaster-system']")
        ET.SubElement(broadcaster, "state_hertz").text = str(state_hertz)
        tree.write(path, encoding="utf-8")

    return TASK13["server"](seed=42, world_transform=configure)


def open_control(world, partition, verification="light", state_source="service"):
    return X3Control(world, partition=partition, timeout_s=9, verification=verification, audit_every=100,
                     state_source=state_source)


def clock_ns(stamp):
    return stamp.sec * 1_000_000_000 + stamp.nsec


class TraceControl(X3Control):
    """Trace early signals alongside normal exact-boundary verification."""

    def __init__(self, world, partition, verification, state_source="service"):
        super().__init__(world, partition=partition, verification=verification, audit_every=100, timeout_s=9,
                         state_source=state_source)
        from gz.msgs10.clock_pb2 import Clock
        from gz.msgs10.pose_v_pb2 import Pose_V
        from gz.msgs10.world_stats_pb2 import WorldStatistics

        self.target_ns = -1
        self.trace = {}
        self.stats_previous = None
        self.stats_intervals = []
        self.capture_stamps = False
        self.clock_stamps = set()
        self.pose_stamps = set()
        transport = self._transport

        def clock(message):
            stamp = clock_ns(message.sim)
            if self.capture_stamps:
                self.clock_stamps.add(stamp)
            if stamp == self.target_ns:
                self.trace.setdefault("clock", time.perf_counter())

        def pose(message):
            stamp = clock_ns(message.header.stamp)
            if self.capture_stamps:
                self.pose_stamps.add(stamp)
            if stamp == self.target_ns:
                self.trace.setdefault("pose", time.perf_counter())

        def stats(message):
            now = time.perf_counter()
            if self.stats_previous is not None:
                self.stats_intervals.append(now-self.stats_previous)
            self.stats_previous = now
            if message.paused and clock_ns(message.sim_time) == self.target_ns:
                self.trace.setdefault("stats", now)
                self.trace.setdefault("stats_iteration", message.iterations)

        for topic, proto, callback in (("clock", Clock, clock), ("pose/info", Pose_V, pose),
                                       ("stats", WorldStatistics, stats)):
            name = transport.prefix + "/" + topic
            if not transport._node.subscribe(proto, name, callback):
                raise DataUnavailableError(f"Cannot trace {name}")
            if name not in transport._subscriptions:
                transport._subscriptions.append(name)

        acknowledge = transport.control

        def record_ack(deadline, **fields):
            self.trace.setdefault("request", time.perf_counter())
            result = acknowledge(deadline, **fields)
            self.trace.setdefault("ack", time.perf_counter())
            return result

        transport.control = record_ack

    def measure(self, count):
        before = self._paused()
        self.target_ns = -1
        self.trace = {}
        self.target_ns = before.timestamp.nanoseconds + count * 4_000_000
        started = time.perf_counter()
        result = self.control_step(ZERO, count)
        end = time.perf_counter()
        assert result.after.iterations == before.iterations + count
        row = {name+"_s": self.trace[name]-started for name in ("ack", "clock", "pose", "stats")
               if name in self.trace}
        row.update(total_s=end-started, iteration=result.after.iterations, timestamp_ns=self.target_ns,
                   ack_latency_s=self.trace["ack"]-self.trace["request"])
        if "clock" in self.trace:
            row["ack_to_clock_s"] = self.trace["clock"]-self.trace["ack"]
            if "stats" in self.trace:
                row["clock_to_stats_s"] = self.trace["stats"]-self.trace["clock"]
            if "pose" in self.trace:
                row["clock_to_pose_s"] = self.trace["pose"]-self.trace["clock"]
        return row


def signal_trial(variant, verification, count, batches, state_source, state_hertz):
    with server(variant, state_hertz) as (world, partition, _, _, diag):
        with TraceControl(world, partition, verification, state_source) as control:
            control.pause()
            trace = TASK13["scripted_rollout"](control)
            ns = 0.004*count
            start = time.perf_counter()
            rows = [control.measure(count) for _ in range(batches)]
            elapsed = time.perf_counter()-start
            cadence = control.stats_intervals[:]
    summary = {}
    for key in ("ack_s", "clock_s", "pose_s", "stats_s", "total_s", "ack_latency_s",
                "ack_to_clock_s", "clock_to_stats_s", "clock_to_pose_s"):
        group = [row[key] for row in rows if key in row]
        if group:
            summary[key] = PREVIOUS["summarize"](group) | {"count": len(group)}
            if key in ("ack_s", "clock_s", "pose_s", "stats_s", "total_s"):
                summary[key]["signal_equivalent_sim_s_per_wall_s"] = ns / statistics.fmean(group)
    return {"variant": variant, "mode": verification, "state_source": state_source,
            "state_hertz_running_config": state_hertz, "substeps": count, "batches": batches,
            "verified_sim_s_per_wall_s": ns*batches/elapsed, "wall_s": elapsed, "timing": summary,
            "stats_interarrival_s": PREVIOUS["summarize"](cadence), "raw_batches": rows,
            "agreement": PREVIOUS["compare_positions"](PREVIOUS["reference"](REFERENCE), trace),
            "server": diag}


def fault_trial():
    evidence = {}
    for change in (-1, 1):
        with PREVIOUS["server"](SETTINGS) as (world, partition, _, _, diag):
            # Short timeout makes the missed-step measurement bounded.
            with X3Control(world, partition=partition, verification="light", timeout_s=4) as control:
                start = control.pause()
                requested = control._transport.control

                def alter(deadline, **fields):
                    return requested(deadline, **(fields | {"multi_step": fields["multi_step"] + change}))

                control._transport.control = alter
                try:
                    control.step(25)
                except (DataUnavailableError, ReadTimeoutError) as error:
                    rejected = f"{type(error).__name__}: {error}"
                else:
                    raise AssertionError("Light mode accepted wrong step count")
                control._transport.control = requested
                final = control.pause()
                evidence[str(change)] = {"rejection": rejected, "requested_steps": 25,
                                         "observed_steps": final.iterations-start.iterations,
                                         "observed_ns": final.timestamp.nanoseconds-start.timestamp.nanoseconds,
                                         "server": diag}
    with PREVIOUS["server"]("stock") as (world, partition, _, _, diag):
        with TraceControl(world, partition, "full") as control:
            start = control.pause()
            control.capture_stamps = True
            end = control.step(100)
            control.read_pose()
            t0, t1 = start.timestamp.nanoseconds, end.timestamp.nanoseconds
            clocks = {s for s in control.clock_stamps if t0 < s < t1}
            poses = {s for s in control.pose_stamps if t0 < s < t1}
            evidence["interior_running"] = {"true_paused_at_ns": t1, "clock_interior_count": len(clocks),
                "pose_interior_count": len(poses), "first_interior_clock_ns": min(clocks),
                "first_interior_pose_ns": min(poses), "first_clock_without_matching_pose_ns": min(clocks-poses),
                "server": diag}
    return evidence


def host_sample():
    parts = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    jiffies = [int(x) for x in parts]
    available = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    cpu_mhz = [float(line.split(":")[1]) for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("cpu MHz")]
    sample = {"idle_ticks": jiffies[3]+jiffies[4], "total_ticks": sum(jiffies),
              "available_bytes": int(available.split()[1])*1024,
              "reported_cpu_mhz_mean": statistics.fmean(cpu_mhz) if cpu_mhz else None}
    return sample


def reset_ready(world, partition, previous, ref_hover, state_source):
    from gz.msgs10.world_control_pb2 import WorldControl

    started = time.perf_counter()
    previous.close()
    reply = TASK13["request"](partition, f"/world/{world}/control", WorldControl(pause=True, reset={"all": True}))
    if not reply["ack"]:
        raise DataUnavailableError("reset.all was rejected")
    time.sleep(0.16)
    control = open_control(world, partition, state_source=state_source)
    try:
        boundary = control.pause()
        if boundary.iterations or boundary.timestamp.nanoseconds:
            raise DataUnavailableError(f"Reset did not return to time and iteration zero: {boundary}")
        hover = TASK13["warmup"](control)
        position = math.dist(ref_hover["position_m"], hover["position_m"])
        if (position != 0 or tuple(hover["orientation_xyzw"]) != tuple(ref_hover["orientation_xyzw"])
                or hover["time_ns"] != ref_hover["time_ns"]):
            raise DataUnavailableError(f"Reset hover mismatched reference: position deviation {position}")
        return control, hover, time.perf_counter()-started
    except BaseException:
        control.close()
        raise


def scaling_work(control, index, barrier):
    trace = TASK13["scripted_rollout"](control)
    agreement = PREVIOUS["compare_positions"](PREVIOUS["reference"](REFERENCE), trace)
    control.control_step(ZERO, 250)
    origin = position_row(control.read_pose())["position_m"]
    barrier.wait(timeout=45)
    sentinel = control.control_step(FORWARD if index == 0 else ZERO, 250)
    dx = position_row(sentinel.observation)["position_m"][0] - origin[0]
    isolation = dx > 0.15 if index == 0 else abs(dx) < 0.015
    control.control_step(ZERO, 250)
    return agreement, dx, isolation


def worker(index, mode, seconds, barrier, records, policy, minimum_resets, state_source, state_hertz):
    try:
        with server(SETTINGS, state_hertz) as (world, partition, _, _, diag):
            control = open_control(world, partition, state_source=state_source)
            client = None
            try:
                control.pause()
                barrier.wait(timeout=45)
                agreement, dx, isolated = scaling_work(control, index, barrier)
                if policy:
                    client = Client(policy.format(index=index), family="AF_UNIX")
                group = diag["process_group"]
                cpu0, rss0 = PREVIOUS["resource_usage"](group)
                peaks = [rss0]
                hosts = []
                reset_times = []
                inference = []
                epoch_counts = {}
                episode_decisions = episode_walls = episode_batches = 0
                batches = 0
                barrier.wait(timeout=60)
                start = time.perf_counter()
                host0 = host_sample()
                if mode == "sustain":
                    hover0 = PREVIOUS["reference"](REFERENCE)[0]
                    control, observation, elapsed = reset_ready(world, partition, control, hover0, state_source)
                    reset_times.append(elapsed)
                    episode_start = start
                else:
                    observation = position_row(control.read_pose())
                while True:
                    now = time.perf_counter()
                    age = now-start
                    if age >= seconds and len(reset_times) >= minimum_resets:
                        break
                    if mode == "sustain" and episode_batches == 300:
                        episode_decisions += episode_batches
                        episode_walls += now-episode_start
                        episode_start = now
                        episode_batches = 0
                        control, observation, elapsed = reset_ready(world, partition, control, hover0, state_source)
                        reset_times.append(elapsed)
                    t0 = time.perf_counter()
                    action = command_from(client, observation) if client else ZERO
                    if client:
                        inference.append(time.perf_counter()-t0)
                    transition = control.control_step(action, 25)
                    observation = position_row(transition.observation)
                    batches += 1
                    episode_batches += 1
                    minute = int((time.perf_counter()-start)//60)
                    if index == 0 and mode == "sustain" and minute not in epoch_counts and minute:
                        print(f"Sustained worker 0: {minute} full minute(s), {batches} decisions, "
                              f"{len(reset_times)} verified resets", flush=True)
                    epoch_counts[minute] = epoch_counts.get(minute, 0) + 1
                    if batches % 50 == 0:
                        peaks.append(PREVIOUS["resource_usage"](group)[1])
                        hosts.append(host_sample())
                end = time.perf_counter()
                cpu1, rss1 = PREVIOUS["resource_usage"](group)
                host1 = host_sample()
            finally:
                if client:
                    client.close()
                control.close()
        wall = end-start
        records.put({"index": index, "partition": partition, "reference": agreement, "isolation_ok": isolated,
                     "isolation_dx_m": dx, "start": start, "end": end, "wall_s": wall, "decisions": batches,
                     "decisions_s": batches/wall, "cpu_percent_one_logical_cpu": 100*(cpu1-cpu0)/wall,
                     "peak_rss_bytes": max(*peaks, rss1), "start_rss_bytes": rss0, "end_rss_bytes": rss1,
                     "host_start": host0, "host_end": host1, "host_samples": hosts,
                     "minute_decisions": epoch_counts, "reset_wall_s": reset_times,
                     "episode_decisions": episode_decisions, "episode_wall_s": episode_walls,
                     "inference_roundtrip_s": PREVIOUS["summarize"](inference) if inference else None, "server": diag})
    except BaseException as error:
        barrier.abort()
        records.put({"index": index, "error": f"{type(error).__name__}: {error}"})
        traceback.print_exc()


def run_workers(
    count, mode, seconds, policy=None, minimum_resets=0, launch_spacing=0.0,
    state_source="service", state_hertz=None,
):
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(count)
    records = ctx.Queue()
    processes = [ctx.Process(target=worker, args=(
                    i, mode, seconds, barrier, records, policy, minimum_resets, state_source, state_hertz))
                 for i in range(count)]
    for process in processes:
        process.start()
        if launch_spacing:
            time.sleep(launch_spacing)
    try:
        results = [records.get(timeout=seconds+360) for _ in processes]
    finally:
        for process in processes:
            process.join(timeout=3)
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
    results.sort(key=lambda row: row["index"])
    if any("error" in row for row in results):
        return {"error": "At least one driver failed", "workers": results}
    total_wall = max(row["end"] for row in results)-min(row["start"] for row in results)
    clock = min(results, key=lambda row: row["start"])
    host_samples = [sample for row in results for sample in
                    [row["host_start"], *row["host_samples"], row["host_end"]]]
    idle = clock["host_end"]["idle_ticks"]-clock["host_start"]["idle_ticks"]
    ticks = clock["host_end"]["total_ticks"]-clock["host_start"]["total_ticks"]
    resets = [r for row in results for r in row["reset_wall_s"]]
    episodes_sec = sum(row["episode_wall_s"] for row in results)
    episode_steps = sum(row["episode_decisions"] for row in results)
    worst = max(row["reference"]["max_m"] for row in results)
    return {"instances": count, "mode": mode, "state_source": state_source,
            "state_hertz_running_config": state_hertz, "wall_s": total_wall, "workers": results,
            "aggregate_decisions_s": sum(row["decisions"] for row in results)/total_wall,
            "mean_worker_decisions_s": statistics.fmean(row["decisions_s"] for row in results),
            "total_cpu_percent_one_logical_cpu": sum(row["cpu_percent_one_logical_cpu"] for row in results),
            "total_peak_rss_bytes": sum(row["peak_rss_bytes"] for row in results),
            "min_host_available_bytes": min(sample["available_bytes"] for sample in host_samples),
            "host_cpu_idle_fraction": idle/ticks,
            "isolation_ok": all(row["isolation_ok"] for row in results),
            "max_reference_deviation_m": worst, "resets": len(resets),
            "reset_wall_s": PREVIOUS["summarize"](resets) if resets else None,
            "effective_aggregate_episode_decisions_s": count*episode_steps/episodes_sec if episodes_sec else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("signals", "fault", "scale", "policy", "sustain"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=("stock", SETTINGS), default=SETTINGS)
    parser.add_argument("--verification", choices=("full", "light"), default="full")
    parser.add_argument("--substeps", type=int, choices=(25, 50), default=25)
    parser.add_argument("--batches", type=int, default=60)
    parser.add_argument("--seconds", type=float, default=14)
    parser.add_argument("--instances", type=int, default=1)
    parser.add_argument("--policy-socket")
    parser.add_argument("--minimum-resets", type=int, default=0)
    parser.add_argument("--launch-spacing", type=float, default=0)
    parser.add_argument("--state-source", choices=("service", "topic"), default="service")
    parser.add_argument("--state-hertz", type=float)
    args = parser.parse_args()
    try:
        if args.mode == "signals":
            result = signal_trial(args.variant, args.verification, args.substeps, args.batches,
                                  args.state_source, args.state_hertz)
        elif args.mode == "fault":
            result = fault_trial()
        else:
            result = run_workers(args.instances, args.mode, args.seconds, args.policy_socket,
                                 args.minimum_resets, args.launch_spacing, args.state_source, args.state_hertz)
    except Exception as error:
        result = {"error": f"{type(error).__name__}: {error}"}
        traceback.print_exc()
    with args.output.open("x") as output:
        json.dump({"schema_version": 1, "result": result}, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"{args.mode}: {result.get('error', 'collected')}", flush=True)
    return int("error" in result)


if __name__ == "__main__":
    raise SystemExit(main())
