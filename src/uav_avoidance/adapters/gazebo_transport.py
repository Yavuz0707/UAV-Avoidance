"""Read-only world discovery and passive observations over Gazebo Transport."""

import math
import queue
import time
from collections.abc import Callable
from threading import TIMEOUT_MAX
from types import TracebackType
from typing import Self, TypeVar
from uuid import uuid4

from ..errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from ..state import (
    CartesianPosition,
    CoordinateFrame,
    ModelIdentity,
    PoseSample,
    QuaternionOrientation,
    SimulationStatistics,
    SimulationTimestamp,
)


_WORLDS_SERVICE = "/gazebo/worlds"
# Gazebo Transport uses unsigned millisecond timeouts.
_MAX_TIMEOUT_MS = 2**32 - 1
_Result = TypeVar("_Result")


def _deadline(timeout_s: float) -> float:
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
        raise ValueError("timeout_s must be finite and nonnegative")
    try:
        finite = math.isfinite(timeout_s)
    except OverflowError:
        finite = False
    if not finite or timeout_s < 0:
        raise ValueError("timeout_s must be finite and nonnegative")
    return time.monotonic() + timeout_s


def _validate_world_name(name: str) -> None:
    if (not isinstance(name, str) or not name or "/" in name
            or name in {".", ".."} or any(character.isspace() for character in name)):
        raise ValueError("world_name must be a single nonblank Gazebo topic segment")


def _request(
    operation: Callable[[int], tuple[bool, _Result]], endpoint: str, deadline: float,
) -> _Result:
    started = time.monotonic()
    remaining = deadline - started
    if remaining < 0.001:
        raise ReadTimeoutError(f"No time remains to request {endpoint}")
    timeout_ms = int(min(remaining, _MAX_TIMEOUT_MS / 1000) * 1000)
    try:
        ok, result = operation(timeout_ms)
    except TimeoutError as error:
        raise ReadTimeoutError(f"Request to {endpoint} timed out") from error
    except (OSError, RuntimeError) as error:
        raise DataUnavailableError(f"Request to {endpoint} failed: {error}") from error
    finished = time.monotonic()
    # The Python API combines timeout and an unsuccessful service result into False.
    if finished > deadline or (not ok and finished >= started + timeout_ms / 1000):
        raise ReadTimeoutError(f"No successful response from {endpoint} before the deadline")
    if not ok:
        raise DataUnavailableError(f"{endpoint} returned an unsuccessful result")
    return result


def _time_ns(value) -> int:
    if value.sec < 0 or not 0 <= value.nsec < 1_000_000_000:
        raise InvalidRecordError("Gazebo time must be nonnegative with a valid nanosecond part")
    return value.sec * 1_000_000_000 + value.nsec


def _clock_timestamp(message) -> SimulationTimestamp:
    if not message.HasField("sim"):
        raise DataUnavailableError("Clock message has no simulation time")
    return SimulationTimestamp(_time_ns(message.sim))


def _simulation_statistics(message) -> SimulationStatistics:
    if not message.HasField("sim_time"):
        raise DataUnavailableError("Statistics message has no simulation time")
    return SimulationStatistics(
        timestamp=SimulationTimestamp(_time_ns(message.sim_time)),
        iterations=message.iterations,
        paused=message.paused,
        step_size_ns=_time_ns(message.step_size) if message.HasField("step_size") else None,
        real_time_ns=_time_ns(message.real_time) if message.HasField("real_time") else None,
        real_time_factor=message.real_time_factor,
    )


def _pose_sample(frame, model: ModelIdentity) -> PoseSample:
    pose = next((entry for entry in frame.pose if entry.id == model.entity_id
                 and entry.name == model.name), None)
    if pose is None:
        raise DataUnavailableError(f"Pose frame has no observation for model {model.name!r}")
    if not frame.HasField("header") or not frame.header.HasField("stamp"):
        raise DataUnavailableError("Pose frame has no simulation timestamp")

    position = None
    if pose.HasField("position"):
        vector = pose.position
        position = CartesianPosition(vector.x, vector.y, vector.z)
    orientation = None
    if pose.HasField("orientation"):
        rotation = pose.orientation
        orientation = QuaternionOrientation(rotation.x, rotation.y, rotation.z, rotation.w)
    if position is None and orientation is None:
        raise DataUnavailableError(f"Pose for model {model.name!r} has no position or orientation")

    return PoseSample(
        model=model,
        timestamp=SimulationTimestamp(_time_ns(frame.header.stamp)),
        frame=CoordinateFrame(reference=model.world_name, body=model.name),
        position=position,
        orientation=orientation,
    )


class _GazeboConnection:
    """Own the native node used for inventory requests and one-shot reads."""

    def __init__(self, *, partition: str | None = None) -> None:
        try:
            from google.protobuf.message import DecodeError
            from gz.msgs10.clock_pb2 import Clock
            from gz.msgs10.empty_pb2 import Empty
            import gz.msgs10.pose_pb2  # Register the nested Pose_V message type.
            from gz.msgs10.pose_v_pb2 import Pose_V
            from gz.msgs10.scene_pb2 import Scene
            from gz.msgs10.stringmsg_v_pb2 import StringMsg_V
            from gz.msgs10.world_stats_pb2 import WorldStatistics
            from gz.transport13 import Node, NodeOptions
        except ImportError as error:
            raise DataUnavailableError(
                "Gazebo Transport 13 and Messages 10 bindings are unavailable. "
                "Use /usr/bin/python3 in the Gazebo container."
            ) from error

        self._clock = Clock
        self._pose = Pose_V
        self._stats = WorldStatistics
        self._empty = Empty
        self._scene = Scene
        self._worlds = StringMsg_V
        self._decode_error = DecodeError
        try:
            if partition is None:
                self._node = Node()
            else:
                options = NodeOptions()
                options.partition = partition
                if options.partition != partition:
                    raise ValueError(f"Invalid Gazebo Transport partition: {partition!r}")
                self._node = Node(options)
        except (OSError, RuntimeError) as error:
            raise DataUnavailableError(f"Could not initialize Gazebo Transport: {error}") from error

    def _get(self, service, response_type, timeout_ms):
        try:
            return self._node.request(service, self._empty(), self._empty, response_type, timeout_ms)
        except self._decode_error as error:
            raise InvalidRecordError(f"Malformed protobuf response from {service}") from error

    def worlds(self, timeout_ms: int) -> tuple[bool, tuple[str, ...]]:
        ok, message = self._get(_WORLDS_SERVICE, self._worlds, timeout_ms)
        return ok, tuple(message.data) if ok else ()

    def models(self, endpoint: str, timeout_ms: int) -> tuple[bool, tuple[tuple[int, str], ...]]:
        ok, message = self._get(endpoint, self._scene, timeout_ms)
        return ok, tuple((model.id, model.name) for model in message.model) if ok else ()

    def _sample(self, topic: str, message_type: type[_Result], deadline: float) -> _Result:
        if time.monotonic() >= deadline:
            raise ReadTimeoutError(f"No time remains to read {topic}")
        samples: queue.Queue[tuple[float, _Result]] = queue.Queue(maxsize=1)

        def receive(message: _Result) -> None:
            try:
                samples.put_nowait((time.monotonic(), message))
            except queue.Full:
                pass

        node = self._node
        try:
            subscribed = node.subscribe(message_type, topic, receive)
        except (OSError, RuntimeError) as error:
            raise DataUnavailableError(f"Could not subscribe to {topic}: {error}") from error
        if not subscribed:
            raise DataUnavailableError(f"Could not subscribe to {topic}")

        try:
            remaining = max(0, deadline - time.monotonic())
            try:
                received_at, message = samples.get(timeout=min(remaining, TIMEOUT_MAX))
            except queue.Empty as error:
                raise ReadTimeoutError(f"No observation received from {topic} before the deadline") from error
            if received_at > deadline:
                raise ReadTimeoutError(f"No observation received from {topic} before the deadline")
            return message
        finally:
            node.unsubscribe(topic)

    def clock(self, prefix: str, deadline: float):
        return self._sample(f"{prefix}/clock", self._clock, deadline)

    def statistics(self, prefix: str, deadline: float):
        return self._sample(f"{prefix}/stats", self._stats, deadline)

    def poses(self, prefix: str, deadline: float):
        return self._sample(f"{prefix}/pose/info", self._pose, deadline)

    def close(self) -> None:
        self._node = None


class GazeboTransportReader:
    """Discover and inspect one world with read-only requests and one-shot reads.

    Pass partition to isolate this reader from the process default GZ_PARTITION.
    Configure GZ_IP before initializing Gazebo Transport. Close the reader, preferably
    with a context manager. Calls on a reader must be serialized.
    """

    def __init__(
        self, world_name: str | None = None, *, timeout_s: float = 3.0, partition: str | None = None,
    ) -> None:
        deadline = _deadline(timeout_s)
        if world_name is not None:
            _validate_world_name(world_name)
        if timeout_s < 0.001:
            raise ReadTimeoutError("Discovery requires at least one millisecond")
        self._connection: _GazeboConnection | None = _GazeboConnection(partition=partition)

        try:
            worlds = self._discover(deadline)
            if not worlds:
                raise DataUnavailableError("Gazebo reported no worlds")
            if world_name is None:
                if len(worlds) != 1:
                    raise DataUnavailableError(f"Select world_name explicitly. Available worlds: {worlds!r}")
                world_name = worlds[0]
                _validate_world_name(world_name)
            elif world_name not in worlds:
                raise DataUnavailableError(f"World {world_name!r} is unavailable. Available worlds: {worlds!r}")
        except BaseException:
            self.close()
            raise

        self._world_name = world_name
        # Entity IDs are only meaningful within this reader session.
        self._run_id = uuid4().hex
        self._inventory: frozenset[ModelIdentity] = frozenset()

    @property
    def world_name(self) -> str:
        return self._world_name

    def _require_connection(self) -> _GazeboConnection:
        if self._connection is None:
            raise DataUnavailableError("Gazebo Transport reader is closed")
        return self._connection

    def _discover(self, deadline: float) -> tuple[str, ...]:
        connection = self._require_connection()
        worlds = _request(connection.worlds, _WORLDS_SERVICE, deadline)
        return tuple(dict.fromkeys(worlds))

    def discover_worlds(self, *, timeout_s: float) -> tuple[str, ...]:
        """Return the current advertised world names without changing selection."""
        return self._discover(_deadline(timeout_s))

    def list_models(self, *, timeout_s: float) -> tuple[ModelIdentity, ...]:
        """Return top-level scene models from the selected world, in reply order."""
        deadline = _deadline(timeout_s)
        connection = self._require_connection()
        endpoint = f"/world/{self._world_name}/scene/info"
        models = _request(lambda ms: connection.models(endpoint, ms), endpoint, deadline)
        inventory = tuple(ModelIdentity(self._run_id, self._world_name, entity_id, name)
                          for entity_id, name in models)
        self._inventory = frozenset(inventory)
        return inventory

    def read_clock(self, *, timeout_s: float) -> SimulationTimestamp:
        """Read simulation time from the selected world's clock topic."""
        deadline = _deadline(timeout_s)
        connection = self._require_connection()
        return _clock_timestamp(connection.clock(f"/world/{self._world_name}", deadline))

    def read_pose(self, model: ModelIdentity, *, timeout_s: float) -> PoseSample:
        """Read one pose frame for a top-level model from the latest inventory."""
        deadline = _deadline(timeout_s)
        connection = self._require_connection()
        if not isinstance(model, ModelIdentity):
            raise InvalidRecordError("model must be a ModelIdentity")
        if model not in self._inventory:
            raise DataUnavailableError("Model is not in this reader's inventory; call list_models first")
        return _pose_sample(connection.poses(f"/world/{self._world_name}", deadline), model)

    def read_statistics(self, *, timeout_s: float) -> SimulationStatistics:
        """Read one world statistics observation."""
        deadline = _deadline(timeout_s)
        connection = self._require_connection()
        return _simulation_statistics(connection.statistics(f"/world/{self._world_name}", deadline))

    def close(self) -> None:
        """Release the owned native node. Repeated calls are harmless."""
        connection, self._connection = self._connection, None
        if connection is not None:
            connection.close()

    def __enter__(self) -> Self:
        self._require_connection()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
