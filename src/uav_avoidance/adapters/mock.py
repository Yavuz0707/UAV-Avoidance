"""Deterministic in-memory reader for unit tests."""

import math
from collections.abc import Mapping

from ..errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from ..state import ModelIdentity, PoseSample, SimulationStatistics


def _check_seconds(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite and nonnegative")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or value < 0:
        raise ValueError(f"{name} must be finite and nonnegative")


class MockStateReader:
    """Serve fixed snapshots and simulate read latency without sleeping.

    Each mapping key is a known model. A None entry means its pose is
    unavailable. Reads whose deadlines are shorter than the configured
    response time raise ReadTimeoutError.
    """

    def __init__(
        self,
        poses: Mapping[ModelIdentity, PoseSample | None] | None = None,
        *,
        statistics: SimulationStatistics | None = None,
        response_time_s: float = 0.0,
    ) -> None:
        _check_seconds("response_time_s", response_time_s)
        self._poses = dict(poses) if poses is not None else {}
        for model, pose in self._poses.items():
            if not isinstance(model, ModelIdentity):
                raise InvalidRecordError("mock inventory keys must be ModelIdentity records")
            if pose is not None and (not isinstance(pose, PoseSample) or pose.model != model):
                raise InvalidRecordError("mock pose must match its inventory key")
        scopes = {(model.run_id, model.world_name) for model in self._poses}
        if len(scopes) > 1:
            raise InvalidRecordError("mock inventory must belong to one run and world")
        if statistics is not None and not isinstance(statistics, SimulationStatistics):
            raise InvalidRecordError("mock statistics must be a SimulationStatistics record")
        self._statistics = statistics
        self._response_time_s = response_time_s

    def _check_timeout(self, timeout_s: float) -> None:
        _check_seconds("timeout_s", timeout_s)
        if timeout_s < self._response_time_s:
            raise ReadTimeoutError("mock read exceeded the requested deadline")

    def list_models(self, *, timeout_s: float) -> tuple[ModelIdentity, ...]:
        self._check_timeout(timeout_s)
        return tuple(self._poses)

    def read_pose(self, model: ModelIdentity, *, timeout_s: float) -> PoseSample:
        self._check_timeout(timeout_s)
        if not isinstance(model, ModelIdentity):
            raise InvalidRecordError("model must be a ModelIdentity")
        pose = self._poses.get(model)
        if pose is None:
            raise DataUnavailableError(f"No pose is available for {model.name!r}")
        return pose

    def read_statistics(self, *, timeout_s: float) -> SimulationStatistics:
        self._check_timeout(timeout_s)
        if self._statistics is None:
            raise DataUnavailableError("No simulation statistics are available")
        return self._statistics
