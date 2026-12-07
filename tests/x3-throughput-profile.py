#!/usr/bin/env python3
"""Measure the stock simulated X3 using disposable, headless Gazebo world copies."""

import argparse
from functools import wraps
import json
import math
import multiprocessing
import os
from pathlib import Path
import runpy
import statistics
import time
import traceback
from unittest.mock import patch
from xml.etree import ElementTree as ET

from uav_avoidance.adapters import x3_control

TASK13 = runpy.run_path(str(Path(__file__).with_name("x3-control-characterization.py")))
ZERO = TASK13["ZERO"]
FORWARD = TASK13["AXES"]["x"]
UNUSED = {"gz-sim-sensors-system", "gz-sim-user-commands-system", "gz-sim-odometry-publisher-system"}
VARIANTS = {
    "stock": (False, 1),
    "lean": (True, 1),
    "uncapped": (False, 0),
    "lean_uncapped": (True, 0),
}


def edit_copy(path, variant, step_ns=4_000_000):
    lean, rtf = VARIANTS[variant]
    tree = ET.parse(path)
    world = tree.find("world")
    world.find("physics/real_time_factor").text = str(rtf)
    world.find("physics/max_step_size").text = str(step_ns / 1e9)
    if lean:
        for parent in [world, *world.findall("include")]:
            for plugin in parent.findall("plugin"):
                if plugin.get("filename") in UNUSED:
                    parent.remove(plugin)
    tree.write(path, encoding="utf-8")


def server(variant, step_ns=4_000_000):
    return TASK13["server"](seed=42, world_transform=lambda path: edit_copy(path, variant, step_ns))


def summarize(values):
    if not values:
        raise ValueError("At least one timing sample is required")
    ordered = sorted(values)
    return {"mean": statistics.fmean(ordered), "median": statistics.median(ordered),
            "p95": ordered[math.ceil(0.95 * len(ordered)) - 1]}


def compare_positions(expected, actual):
    if not expected or len(expected) != len(actual):
        raise ValueError("Trajectories have unequal or empty sample counts")
    if any(left["time_ns"] != right["time_ns"] for left, right in zip(expected, actual, strict=True)):
        raise ValueError("Trajectories do not share the same timestamps")
    errors = [math.dist(left["position_m"], right["position_m"])
              for left, right in zip(expected, actual, strict=True)]
    return {"samples": len(errors), "max_m": max(errors), "mean_m": statistics.fmean(errors),
            "exact": not any(errors)}


def project_budget(rate):
    """Estimate loop-only wall time from a measured aggregate sim/wall rate."""
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("Throughput must be finite and positive")
    steps_per_hour = 3600 * rate / 0.1
    return {"steps_per_hour": steps_per_hour,
            "training_hours": {str(steps): steps / steps_per_hour for steps in (100_000, 500_000, 1_000_000)},
            "evaluation_hours": 2500 * 30 / (3600 * rate)}


def reference(directory):
    path = directory / "repeat.json"
    data = json.loads(path.read_text())
    if data["seed"] != 42:
        raise ValueError("Expected the Task 13.3 seed-42 reference")
    return data["cases"]["run_1"]["samples"]


class ProfiledControl(x3_control.X3Control):
    """Measure nested waits without changing the production control adapter."""

    def __init__(self, world, partition):
        super().__init__(world, partition=partition, timeout_s=12)
        self.costs = {}
        self._transport.control = self.timed("service_ack_s", self._transport.control)
        self._transport.poses.wait = self.timed("pose_wait_decode_s", self._transport.poses.wait)

    def timed(self, key, call):
        @wraps(call)
        def measure(*args, **kwargs):
            start = time.perf_counter()
            try:
                return call(*args, **kwargs)
            finally:
                self.costs[key] = self.costs.get(key, 0) + time.perf_counter() - start
        return measure

    def _statistics(self, *args, **kwargs):
        return self.timed("run_stats_wait_s", super()._statistics)(*args, **kwargs)

    def _verify_delta(self, before, after):
        return self.timed("verify_delta_s", super()._verify_delta)(before, after)

    def measured_batch(self, action, count):
        self.costs = {}
        start = time.perf_counter()
        self.timed("send_twist_s", self.send_twist)(*action)
        self.timed("settle_s", time.sleep)(self._settle_s)
        after = self.step(count)
        observation = self.read_pose()
        elapsed = time.perf_counter() - start
        self.costs["python_other_s"] = max(0, elapsed - sum(self.costs.values()))
        self.costs["total_s"] = elapsed
        return after, observation, self.costs


def optimize(variant, ref, batches):
    with server(variant) as (world, partition, _, _, diag):
        with ProfiledControl(world, partition) as control:
            control.pause()
            trace = TASK13["scripted_rollout"](control)
            agreement = compare_positions(ref, trace)
            control.send_twist(*ZERO)
            time.sleep(0.05)
            start = time.perf_counter()
            rows = []
            for _ in range(batches):
                _, _, timings = control.measured_batch(ZERO, 25)
                rows.append(timings)
            elapsed = time.perf_counter() - start
    return {"variant": variant, "trajectory": trace, "agreement": agreement,
            "batches": batches, "wall_s": elapsed, "sim_s": batches / 10,
            "sim_s_per_wall_s": batches / 10 / elapsed, "samples": rows,
            "components_s": {key: summarize([row[key] for row in rows]) for key in rows[0]},
            "server": diag}


def batch_curve(variant):
    with server(variant) as (world, partition, _, _, diag):
        with ProfiledControl(world, partition) as control:
            control.pause()
            TASK13["warmup"](control)
            result = []
            for count, repeats in ((25, 18), (100, 8), (250, 5), (1000, 3), (2500, 1)):
                start = time.perf_counter()
                timings = []
                for _ in range(repeats):
                    control.costs = {}
                    control.step(count)
                    timings.append(control.costs)
                elapsed = time.perf_counter() - start
                simulated = count * repeats * 0.004
                result.append({"substeps": count, "requests": repeats, "sim_s": simulated, "wall_s": elapsed,
                               "sim_s_per_wall_s": simulated / elapsed, "samples": timings})
    return {"variant": variant, "curve": result, "server": diag}


def resource_usage(group):
    """Sum CPU ticks and resident pages for the Gazebo process group and this driver."""
    cpu_ticks = resident_pages = 0
    for record in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = record.read_text().rsplit(")", 1)[1].split()
            if int(fields[2]) != group and int(record.parent.name) != os.getpid():
                continue
            cpu_ticks += int(fields[11]) + int(fields[12])
            resident_pages += int(fields[21])
        except (OSError, ValueError, IndexError):
            continue
    return cpu_ticks / os.sysconf("SC_CLK_TCK"), resident_pages * os.sysconf("SC_PAGE_SIZE")


def parallel_worker(index, variant, ref, barrier, results, seconds):
    try:
        with server(variant) as (world, partition, _, _, diag):
            with x3_control.X3Control(world, partition=partition, timeout_s=12) as control:
                control.pause()
                # Overlap the reference trajectories to exercise the shared
                # network namespace using only the Transport partitions.
                barrier.wait(timeout=45)
                trace = TASK13["scripted_rollout"](control)
                agreement = compare_positions(ref, trace)
                control.control_step(ZERO, 250)
                # Distinct input in one partition while other sessions hold.
                start_m = TASK13["snapshot"](control.read_pose())["position_m"]
                barrier.wait(timeout=45)
                sentinel = control.control_step(FORWARD if index == 0 else ZERO, 250)
                end_m = TASK13["snapshot"](sentinel.observation)["position_m"]
                sentinel_dx = end_m[0] - start_m[0]
                isolation_ok = sentinel_dx > 0.15 if index == 0 else abs(sentinel_dx) < 0.015
                control.control_step(ZERO, 250)
                barrier.wait(timeout=45)
                cpu0, rss = resource_usage(diag["process_group"])
                started = time.perf_counter()
                batches = 0
                peaks = [rss]
                while time.perf_counter() - started < seconds:
                    control.control_step(ZERO, 25)
                    batches += 1
                    if batches % 10 == 0:
                        peaks.append(resource_usage(diag["process_group"])[1])
                ended = time.perf_counter()
                cpu1, rss = resource_usage(diag["process_group"])
        elapsed = ended - started
        results.put({"index": index, "partition": partition, "batches": batches, "start": started,
                     "end": ended, "wall_s": elapsed, "sim_s": batches / 10,
                     "sim_s_per_wall_s": batches / 10 / elapsed,
                     "cpu_percent_one_logical_cpu": 100 * (cpu1 - cpu0) / elapsed,
                     "peak_sampled_rss_bytes": max(*peaks, rss), "agreement": agreement,
                     "sentinel_dx_m": sentinel_dx, "isolation_ok": isolation_ok, "trajectory": trace,
                     "server": diag})
    except BaseException as error:
        barrier.abort()
        results.put({"index": index, "error": f"{type(error).__name__}: {error}"})
        traceback.print_exc()


def scale(count, variant, ref, seconds):
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(count)
    results = context.Queue()
    workers = [context.Process(target=parallel_worker, args=(i, variant, ref, barrier, results, seconds))
               for i in range(count)]
    for worker in workers:
        worker.start()
    try:
        records = [results.get(timeout=seconds + 75) for _ in workers]
    finally:
        for worker in workers:
            worker.join(timeout=3)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=3)
    records.sort(key=lambda record: record["index"])
    result = {"instances": count, "variant": variant, "workers": records,
              "worker_exit_codes": [worker.exitcode for worker in workers]}
    if any("error" in record for record in records):
        result["error"] = "At least one scaling worker failed"
        return result
    simulated = sum(record["sim_s"] for record in records)
    wall = max(record["end"] for record in records) - min(record["start"] for record in records)
    result.update({"sim_s": simulated, "wall_s": wall, "aggregate_sim_s_per_wall_s": simulated / wall,
                   "mean_worker_sim_s_per_wall_s": statistics.fmean(
                       record["sim_s_per_wall_s"] for record in records),
                   "isolated": all(record["isolation_ok"] for record in records)
                   and len({record["partition"] for record in records}) == count,
                   "reference_exact": all(record["agreement"]["exact"] for record in records),
                   "max_deviation_m": max(record["agreement"]["max_m"] for record in records)})
    return result


def physics_response(step_ns):
    with patch.object(x3_control, "STEP_NS", step_ns):
        with server("stock", step_ns) as (world, partition, _, _, diag):
            with x3_control.X3Control(world, partition=partition, timeout_s=12) as control:
                control.pause()
                control.send_twist(0, 0, 0.1, 0)
                time.sleep(0.05)
                control.step(3_960_000_000 // step_ns)
                control.send_twist(*ZERO)
                time.sleep(0.05)
                control.step(2_640_000_000 // step_ns)
                started = time.perf_counter()
                samples = TASK13["rollout"](control, FORWARD, count=25, substeps=120_000_000 // step_ns)
                wall = time.perf_counter() - started
                metrics = TASK13["curve_metrics"](samples, "x")
                altitude = [row["position_m"][2] for row in samples]
                peak_speed = max(math.hypot(*row["velocity_world_mps"]) for row in samples[1:])
    return {"step_ns": step_ns, "rtf": 1.0, "samples": samples, "metrics": metrics, "sim_s": 3,
            "wall_s": wall, "sim_s_per_wall_s": 3 / wall, "altitude_delta_mm": 1000*(altitude[-1]-altitude[0]),
            "altitude_span_mm": 1000*(max(altitude)-min(altitude)), "minimum_z_m": min(altitude),
            "peak_speed_mps": peak_speed, "bounded_airborne": min(altitude) > 0.15 and peak_speed < 2,
            "server": diag}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["optimize", "curve", "scale", "physics"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference-dir", type=Path, default=Path("results/task13-3-jWjoUREk"))
    parser.add_argument("--variant", choices=VARIANTS, default="stock")
    parser.add_argument("--batches", type=int, default=210)
    parser.add_argument("--seconds", type=float, default=18)
    parser.add_argument("--instances", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--step-ms", type=int, choices=(4, 8, 12), default=4)
    args = parser.parse_args()
    operations = {
        "optimize": lambda: optimize(args.variant, reference(args.reference_dir), args.batches),
        "curve": lambda: batch_curve(args.variant),
        "scale": lambda: scale(args.instances, args.variant, reference(args.reference_dir), args.seconds),
        "physics": lambda: physics_response(args.step_ms * 1_000_000),
    }
    try:
        result = operations[args.phase]()
    except Exception as error:
        result = {"error": f"{type(error).__name__}: {error}"}
        traceback.print_exc()
    with args.output.open("x", encoding="utf-8") as output:
        json.dump({"schema_version": 1, "phase": args.phase, "result": result}, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"{args.phase}: {result.get('error', 'collected')}", flush=True)
    return int("error" in result)


if __name__ == "__main__":
    raise SystemExit(main())
