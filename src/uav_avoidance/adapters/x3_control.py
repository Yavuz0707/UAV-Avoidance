"""Synchronous control of the stock simulated X3 in a private Gazebo world."""

from dataclasses import dataclass
import math
from threading import Condition
import time

from .gazebo_transport import (
    GazeboTransportReader, _clock_timestamp, _deadline, _pose_sample, _request, _simulation_statistics, _validate_world_name,
)
from ..errors import DataUnavailableError, ReadTimeoutError
from ..state import PoseSample, SimulationStatistics

STEP_NS = 4_000_000
TWIST_TOPIC = "/X3/gazebo/command/twist"


@dataclass(frozen=True, slots=True)
class PoseObservation:
    pose: PoseSample
    linear_velocity_world_mps: tuple[float, float, float] | None


@dataclass(frozen=True, slots=True)
class ControlStep:
    observation: PoseObservation
    before: SimulationStatistics
    after: SimulationStatistics
    wall_seconds: float


class _Stream:
    """One latest sample with its reception sequence, on a persistent subscription."""

    def __init__(self):
        self._condition = Condition()
        self._message = None
        self._sequence = 0

    @property
    def sequence(self):
        with self._condition:
            return self._sequence

    def receive(self, message):
        with self._condition:
            self._message = message
            self._sequence += 1
            self._condition.notify_all()

    def wait(self, accept, deadline, label, *, since=0):
        with self._condition:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ReadTimeoutError(f"No qualifying X3 {label} before the deadline")
                if self._sequence > since:
                    value = accept(self._message)
                    if value is not None:
                        return value
                self._condition.wait(remaining)


class _GazeboControlTransport:
    def __init__(self, world_name, partition, timeout_s):
        from gz.msgs10.boolean_pb2 import Boolean
        import gz.msgs10.pose_pb2  # Register nested Pose in the native binding.
        from gz.msgs10.pose_v_pb2 import Pose_V
        from gz.msgs10.twist_pb2 import Twist
        from gz.msgs10.world_control_pb2 import WorldControl
        from gz.msgs10.world_stats_pb2 import WorldStatistics
        from gz.transport13 import Node, NodeOptions

        deadline = _deadline(timeout_s)
        self.prefix = f"/world/{world_name}"
        self._subscriptions = []
        self._publisher = None
        options = NodeOptions()
        options.partition = partition
        if options.partition != partition:
            raise ValueError(f"Invalid Gazebo Transport partition: {partition!r}")
        self._node = Node(options)
        self._Twist = Twist
        self._WorldControl = WorldControl
        self._Boolean = Boolean
        self.stats = _Stream()
        self.poses = _Stream()
        try:
            with GazeboTransportReader(world_name, partition=partition, timeout_s=timeout_s) as reader:
                self.model = next((model for model in reader.list_models(
                    timeout_s=max(0, deadline - time.monotonic())
                ) if model.name == "x3"), None)
            if self.model is None:
                raise DataUnavailableError(f"No x3 model in {world_name}")
            for suffix, proto, callback in (
                ("stats", WorldStatistics, self.stats.receive), ("pose/info", Pose_V, self.poses.receive),
            ):
                topic = f"{self.prefix}/{suffix}"
                if not self._node.subscribe(proto, topic, callback):
                    raise DataUnavailableError(f"Cannot subscribe to {topic}")
                self._subscriptions.append(topic)
            self._publisher = self._node.advertise(TWIST_TOPIC, Twist)
            if not self._publisher.valid():
                raise DataUnavailableError(f"Cannot advertise {TWIST_TOPIC}")
            while not self._publisher.has_connections():
                if time.monotonic() >= deadline:
                    raise ReadTimeoutError(f"No subscriber for {TWIST_TOPIC}")
                time.sleep(0.005)
        except BaseException:
            self.close()
            raise

    def enable_boundary_state(self, *, use_topic=False):
        from gz.msgs10.clock_pb2 import Clock
        from gz.msgs10.empty_pb2 import Empty
        from gz.msgs10.serialized_map_pb2 import SerializedStepMap

        self.clock = _Stream()
        self._Empty = Empty
        self._SerializedStepMap = SerializedStepMap
        topic = self.prefix + "/clock"
        if not self._node.subscribe(Clock, topic, self.clock.receive):
            raise DataUnavailableError(f"Cannot subscribe to {topic}")
        self._subscriptions.append(topic)
        if use_topic:
            self.states = _Stream()
            topic = self.prefix + "/state"
            if not self._node.subscribe(SerializedStepMap, topic, self.states.receive):
                raise DataUnavailableError(f"Cannot subscribe to {topic}")
            self._subscriptions.append(topic)

    def read_state_statistics(self, deadline):
        endpoint = self.prefix + "/state"
        response = _request(lambda ms: self._node.request(
            endpoint, self._Empty(), self._Empty, self._SerializedStepMap, ms
        ), endpoint, deadline)
        if not response.HasField("stats"):
            raise DataUnavailableError(f"Missing world statistics from {endpoint}")
        return _simulation_statistics(response.stats)

    def control(self, deadline, **fields):
        endpoint = self.prefix + "/control"
        request = self._WorldControl(**fields)
        reply = _request(lambda ms: self._node.request(
            endpoint, request, self._WorldControl, self._Boolean, ms
        ), endpoint, deadline)
        if not reply.data:
            raise DataUnavailableError(f"Rejected by {endpoint}")

    def publish(self, vx, vy, vz, yaw_rate):
        message = self._Twist()
        message.linear.x, message.linear.y, message.linear.z = vx, vy, vz
        message.angular.z = yaw_rate
        if not self._publisher.publish(message):
            raise DataUnavailableError(f"Publish failed on {TWIST_TOPIC}")

    def close(self):
        for topic in self._subscriptions:
            self._node.unsubscribe(topic)
        self._subscriptions.clear()
        self._publisher = self._node = None


class X3Control:
    """One exclusive, sequential controller for a stock 4 ms Gazebo X3 world.

    Use a private Gazebo partition. Full mode uses the world statistics topic.
    Light mode verifies the same boundary in SceneBroadcaster state and audits
    it periodically against the statistics topic. A paused pose must match that
    timestamp exactly. A Twist publish has no controller-side acknowledgment.
    """

    def __init__(
        self, world_name: str, *, partition: str, timeout_s: float = 5.0, settle_s: float = 0.025,
        verification: str = "full", audit_every: int = 100, state_source: str = "service",
    ):
        _validate_world_name(world_name)
        if not isinstance(partition, str) or not partition.strip():
            raise ValueError("A private Gazebo partition is required")
        if not math.isfinite(settle_s) or not 0 <= settle_s < timeout_s:
            raise ValueError("Setpoint settling time must be nonnegative and below the operation timeout")
        if verification not in ("full", "light"):
            raise ValueError("verification must be 'full' or 'light'")
        if state_source not in ("service", "topic"):
            raise ValueError("state_source must be 'service' or 'topic'")
        if type(audit_every) is not int or audit_every < 1:
            raise ValueError("audit_every must be a positive integer")
        _deadline(timeout_s)
        self._transport = _GazeboControlTransport(world_name, partition, timeout_s)
        if verification == "light":
            try:
                self._transport.enable_boundary_state(use_topic=state_source == "topic")
            except BaseException:
                self._transport.close()
                raise
        self._verification = verification
        self._audit_every = audit_every
        self._state_source = state_source
        self._completed_batches = 0
        self._timeout_s = timeout_s
        self._settle_s = settle_s
        self._boundary: SimulationStatistics | None = None
        self._prior_pose: PoseSample | None = None
        self._closed = False

    def _start(self):
        if self._closed:
            raise DataUnavailableError("X3 control session is closed")
        return _deadline(self._timeout_s)

    @staticmethod
    def _verify_delta(before, after):
        iterations = after.iterations - before.iterations
        elapsed = after.timestamp.nanoseconds - before.timestamp.nanoseconds
        if iterations < 0 or elapsed != iterations * STEP_NS:
            raise DataUnavailableError(f"Unexpected X3 timing delta: {iterations} iterations, {elapsed} ns")

    def _statistics(self, deadline, predicate, *, since=0):
        def accept(message):
            stats = _simulation_statistics(message)
            if stats.step_size_ns not in (None, 0, STEP_NS):
                raise DataUnavailableError(f"Unexpected X3 physics step: {stats.step_size_ns} ns")
            return stats if predicate(stats) else None

        return self._transport.stats.wait(accept, deadline, "statistics", since=since)

    def pause(self) -> SimulationStatistics:
        """Acknowledge pause and return a confirmed paused iteration/time."""
        deadline = self._start()
        before = self._boundary or self._statistics(deadline, lambda _: True)
        self._boundary = None
        since = self._transport.stats.sequence
        self._transport.control(deadline, pause=True)
        after = self._statistics(deadline, lambda stats: stats.paused, since=since)
        self._verify_delta(before, after)
        self._boundary = after
        return after

    def resume(self) -> SimulationStatistics:
        """Acknowledge resume and require an advancing running iteration/time."""
        deadline = self._start()
        before = self._boundary or self._statistics(deadline, lambda _: True)
        self._boundary = None
        since = self._transport.stats.sequence
        self._transport.control(deadline, pause=False)
        after = self._statistics(deadline, lambda stats: not stats.paused and
                                 stats.iterations > before.iterations, since=since)
        self._verify_delta(before, after)
        self._boundary = after
        return after

    @staticmethod
    def _validate_count(n_substeps):
        if type(n_substeps) is not int or not 1 <= n_substeps < 2**32:
            raise ValueError("Number of substeps must be a positive uint32")

    def _paused(self):
        if self._boundary is None or not self._boundary.paused:
            raise DataUnavailableError("Call pause() to establish a paused boundary")
        return self._boundary

    def _light_boundary(self, before, target, deadline, *, clock_since, state_since):
        expected_ns = before.timestamp.nanoseconds + (target - before.iterations) * STEP_NS

        def reached(message):
            stamp = _clock_timestamp(message)
            if stamp.nanoseconds > expected_ns:
                raise DataUnavailableError(f"Clock passed expected X3 boundary {expected_ns} ns")
            return stamp if stamp.nanoseconds == expected_ns else None

        def check_stats(stats, *, allow_older=False):
            if stats.timestamp.nanoseconds > expected_ns or stats.iterations > target:
                raise DataUnavailableError(f"World advanced past expected X3 boundary {target}")
            if allow_older and stats.timestamp.nanoseconds < expected_ns:
                return None
            if not stats.paused:
                return None
            self._verify_delta(before, stats)
            if stats.iterations != target or stats.timestamp.nanoseconds != expected_ns:
                raise DataUnavailableError(f"Unexpected paused X3 state: {stats}")
            return stats

        self._transport.clock.wait(reached, deadline, "boundary clock", since=clock_since)
        if self._state_source == "topic":
            def accept(message):
                if not message.HasField("stats"):
                    return None
                return check_stats(_simulation_statistics(message.stats), allow_older=True)

            return self._transport.states.wait(accept, deadline, "paused state", since=state_since)
        while time.monotonic() < deadline:
            result = check_stats(self._transport.read_state_statistics(deadline))
            if result is not None:
                return result
        raise ReadTimeoutError(f"No paused state at X3 boundary {target}")

    def step(self, n_substeps: int) -> SimulationStatistics:
        """Advance a paused world by exactly n_substeps and verify the endpoint."""
        self._validate_count(n_substeps)
        deadline = self._start()
        before = self._paused()
        target = before.iterations + n_substeps
        self._boundary = None
        since = self._transport.stats.sequence
        light = self._verification == "light"
        clock_since = self._transport.clock.sequence if light else 0
        state_since = self._transport.states.sequence if light and self._state_source == "topic" else 0
        self._transport.control(deadline, pause=True, multi_step=n_substeps)
        after = None
        if light:
            after = self._light_boundary(before, target, deadline, clock_since=clock_since, state_since=state_since)
        if not light or (self._completed_batches + 1) % self._audit_every == 0:
            audit = self._statistics(deadline, lambda stats: stats.paused and
                                     stats.iterations >= target, since=since)
            self._verify_delta(before, audit)
            if audit.iterations != target:
                raise DataUnavailableError(f"Expected paused iteration {target}, got {audit.iterations}")
            after = audit
        self._completed_batches += 1
        self._boundary = after
        return after

    def send_twist(self, vx: float, vy: float, vz: float, yaw_rate: float) -> None:
        """Publish a finite body-frame setpoint in m/s and yaw rate in rad/s."""
        self._start()
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in (vx, vy, vz, yaw_rate)):
            raise ValueError("Twist components must be finite numbers")
        self._transport.publish(vx, vy, vz, yaw_rate)

    def read_pose(self) -> PoseObservation:
        """Return a complete pose no older than the last verified boundary."""
        deadline = self._start()
        boundary = self._boundary
        if boundary is None:
            raise DataUnavailableError("Establish a verified world boundary before reading a pose")
        stamp = boundary.timestamp.nanoseconds

        def accept(message):
            if not message.HasField("header") or not message.header.HasField("stamp"):
                return None
            observed = message.header.stamp.sec * 1_000_000_000 + message.header.stamp.nsec
            if observed < stamp:
                return None
            if boundary.paused and observed != stamp:
                raise DataUnavailableError("Received a future pose while the world should be paused")
            pose = _pose_sample(message, self._transport.model)
            return pose if pose.position is not None and pose.orientation is not None else None

        pose = self._transport.poses.wait(accept, deadline, "pose")
        velocity = None
        previous = self._prior_pose
        if previous is not None:
            elapsed = (pose.timestamp.nanoseconds - previous.timestamp.nanoseconds) / 1e9
            if elapsed > 0:
                velocity = tuple((getattr(pose.position, axis) - getattr(previous.position, axis)) / elapsed
                                 for axis in "xyz")
            elif elapsed < 0:
                raise DataUnavailableError("Pose time moved backwards. Open a new session after a reset.")
        self._prior_pose = pose
        return PoseObservation(pose, velocity)

    def control_step(self, action: tuple[float, float, float, float], n_substeps: int) -> ControlStep:
        """Publish a setpoint, verify one paused step batch, and sample its exact endpoint."""
        self._validate_count(n_substeps)
        self._start()
        before = self._paused()
        started = time.monotonic()
        self.send_twist(*action)
        time.sleep(self._settle_s)
        after = self.step(n_substeps)
        return ControlStep(self.read_pose(), before, after, time.monotonic() - started)

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._transport.close()

    def __enter__(self):
        self._start()
        return self

    def __exit__(self, *exc):
        self.close()
