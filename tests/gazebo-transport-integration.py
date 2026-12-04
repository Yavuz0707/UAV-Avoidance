#!/usr/bin/env python3
"""Verify passive observations and export with one isolated headless world."""

import argparse
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from uav_avoidance.adapters.gazebo_transport import (
    GazeboTransportReader,
    _clock_timestamp,
    _simulation_statistics,
)
from uav_avoidance.analysis.export import ExportRecord, read_csv, read_ndjson, write_csv, write_ndjson
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from uav_avoidance.state import ModelIdentity, PoseSample, SimulationStatistics, SimulationTimestamp


SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"
CASES = {
    "empty": ("task1_empty", set()),
    "civilian_demo": ("civilian_demo", {"ground_plane", "drop_cube"}),
}


def verify_protobuf_defaults() -> SimulationStatistics:
    from gz.msgs10.clock_pb2 import Clock
    from gz.msgs10.world_stats_pb2 import WorldStatistics

    clock = Clock()
    clock.sim.SetInParent()
    received = Clock.FromString(clock.SerializeToString())
    assert _clock_timestamp(received).nanoseconds == 0
    missing = Clock.FromString(Clock().SerializeToString())
    try:
        _clock_timestamp(missing)
    except DataUnavailableError:
        pass
    else:
        raise AssertionError("Absent simulation time was accepted as zero")

    stats = WorldStatistics()
    stats.sim_time.SetInParent()
    stats.step_size.SetInParent()
    converted = _simulation_statistics(WorldStatistics.FromString(stats.SerializeToString()))
    assert converted.timestamp.nanoseconds == 0
    assert converted.step_size_ns == 0 and converted.real_time_ns is None
    assert converted.iterations == 0 and converted.paused is False
    assert converted.real_time_factor == 0.0
    print("PASS protobuf round trip: present zero time, zero scalars, and absent real time")

    return converted


def verify_cube_fall(
    reader: GazeboTransportReader, cube: ModelIdentity, early: PoseSample,
) -> PoseSample:
    time_s = early.timestamp.nanoseconds / 1_000_000_000
    assert 0 < time_s <= 0.38, early
    assert early.position is not None
    expected_height = 1.2 - 0.5 * 9.81 * time_s**2
    assert abs(early.position.z - expected_height) <= 0.01, early

    settled = early
    deadline = time.monotonic() + 5
    while settled.timestamp.nanoseconds < 1_000_000_000:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError("Cube did not reach one simulated second during the test window")
        time.sleep(min(0.15, remaining / 2))
        settled = reader.read_pose(cube, timeout_s=min(1, max(0, deadline - time.monotonic())))
    assert settled.position is not None
    assert abs(settled.position.z - 0.3) < 0.01, settled
    print(f"PASS cube poses: {time_s:.3f}s -> z={early.position.z:.6f} m; "
          f"{settled.timestamp.nanoseconds / 1_000_000_000:.3f}s -> z={settled.position.z:.6f} m")

    return settled


def verify_exports(records: tuple[ExportRecord, ...], live_count: int) -> None:
    with tempfile.TemporaryDirectory(prefix="physics-e2e-") as directory:
        output = Path(directory)
        for suffix, write, read in (
            ("csv", write_csv, read_csv),
            ("ndjson", write_ndjson, read_ndjson),
        ):
            path = output / f"observations.{suffix}"
            write(path, records)
            restored = read(path)
            assert restored == records, (suffix, restored, records)
            live_stats = restored[1].observation
            assert isinstance(live_stats, SimulationStatistics) and live_stats.paused is False
            fixture_count = len(records) - live_count
            if fixture_count:
                fixture = restored[-1].observation
                assert isinstance(fixture, SimulationStatistics)
                assert fixture.real_time_ns is None and fixture.step_size_ns == 0
                assert fixture.timestamp.nanoseconds == 0 and fixture.paused is False
            print(f"PASS {suffix.upper()} round trip: {live_count} live, {fixture_count} fixture")

            try:
                write(path, (records[0], object()))
            except InvalidRecordError:
                assert read(path) == records, f"{suffix} changed after invalid export"
            else:
                raise AssertionError(f"{suffix} accepted an invalid observation")

            try:
                write(output / "missing" / path.name, records)
            except FileNotFoundError:
                print(f"PASS {suffix.upper()} errors: InvalidRecordError and FileNotFoundError")
            else:
                raise AssertionError(f"{suffix} export accepted a missing parent directory")
        assert {path.name for path in output.iterdir()} == {"observations.csv", "observations.ndjson"}
    assert not output.exists(), output
    print("PASS cleanup: temporary export directory removed")


def probe(filename: str) -> None:
    world, expected_models = CASES[filename]
    partition = f"uav-physics-e2e-{uuid4().hex}"
    os.environ.update(GZ_PARTITION=partition, GZ_IP="127.0.0.1")
    for display in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(display, None)

    absent_time_fixture = verify_protobuf_defaults() if filename == "empty" else None

    started = time.monotonic()
    try:
        with GazeboTransportReader(timeout_s=0.25):
            raise AssertionError("Discovery succeeded before starting the simulator")
    except ReadTimeoutError:
        elapsed = time.monotonic() - started
        # The wall time includes native node startup and teardown.
        assert elapsed < 2, f"No-provider timeout was unexpectedly slow: {elapsed:.3f}s"
        print(f"PASS no provider: ReadTimeoutError in {elapsed:.3f}s")

    with tempfile.TemporaryFile(mode="w+t") as log:
        server = subprocess.Popen(
            ["gz", "sim", "-s", "-r", "--iterations", "12000", f"{filename}.sdf"],
            cwd=SCENARIOS, start_new_session=True, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            with GazeboTransportReader(world, timeout_s=4) as reader:
                models = reader.list_models(timeout_s=2)
                if filename == "civilian_demo":
                    cube = next(model for model in models if model.name == "drop_cube")
                    early = reader.read_pose(cube, timeout_s=2)
                worlds = reader.discover_worlds(timeout_s=2)
                assert worlds == (world,), worlds
                print(f"PASS discovery: {worlds!r}")
                assert {entry.name for entry in models} == expected_models, models
                assert all(isinstance(entry, ModelIdentity) and entry.world_name == world
                           for entry in models), models
                assert len(models) == len(expected_models), models
                print(f"PASS inventory: {tuple(entry.name for entry in models)!r}")
                clock = reader.read_clock(timeout_s=2)
                stats = reader.read_statistics(timeout_s=2)
                assert isinstance(clock, SimulationTimestamp), clock
                assert isinstance(stats, SimulationStatistics), stats
                assert clock.nanoseconds > 0 and stats.timestamp.nanoseconds > 0
                assert stats.iterations is not None and stats.iterations > 0
                assert stats.step_size_ns == 1_000_000 and stats.paused is False
                print(f"PASS clock and stats: clock={clock.nanoseconds} ns, "
                      f"stats={stats.timestamp.nanoseconds} ns, iterations={stats.iterations}, "
                      f"step={stats.step_size_ns} ns, paused={stats.paused}")
                run_id = partition
                observations = [clock, stats]
                if filename == "civilian_demo":
                    settled = verify_cube_fall(reader, cube, early)
                    for pose in (early, settled):
                        assert pose.model == cube and pose.frame.reference == world
                        assert pose.frame.body == cube.name
                    run_id = cube.run_id
                    observations.extend((early, settled))

            records = tuple(ExportRecord(run_id, world, observation) for observation in observations)
            if absent_time_fixture is not None:
                records += (ExportRecord("protobuf-presence-fixture", world, absent_time_fixture),)
            verify_exports(records, len(observations))
            try:
                reader.list_models(timeout_s=1)
            except DataUnavailableError:
                print("PASS cleanup: closed reader rejects further reads")
            else:
                raise AssertionError("Closed reader accepted an inventory request")

            try:
                with GazeboTransportReader("unavailable_test_world", timeout_s=2):
                    raise AssertionError("Selected a world that is not running")
            except DataUnavailableError as error:
                assert world in str(error), error
                print(f"PASS unavailable world: {error}")
        except Exception:
            log.seek(0)
            print(log.read(), end="")
            raise
        finally:
            if server.poll() is None:
                try:
                    os.killpg(server.pid, signal.SIGINT)
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait(timeout=3)
                    raise AssertionError("Gazebo required SIGKILL to stop")
        assert server.returncode in (0, -signal.SIGINT), server.returncode
        print(f"PASS cleanup: Gazebo server reaped (status {server.returncode})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", choices=CASES)
    probe(parser.parse_args().world)


if __name__ == "__main__":
    main()
