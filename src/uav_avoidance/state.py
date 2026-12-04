"""Immutable records for passive simulation observations."""

import math
from dataclasses import dataclass

from .errors import InvalidRecordError


def _nonnegative_int(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise InvalidRecordError(f"{name} must be a nonnegative integer")


def _finite_number(name: str, value: float) -> None:
    if type(value) not in (int, float):
        raise InvalidRecordError(f"{name} must be a finite real number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise InvalidRecordError(f"{name} must be a finite real number")


def _required_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRecordError(f"{name} must be a nonblank string")


@dataclass(frozen=True, slots=True)
class SimulationTimestamp:
    """Nonnegative simulation time in nanoseconds within one run."""

    nanoseconds: int

    def __post_init__(self) -> None:
        _nonnegative_int("nanoseconds", self.nanoseconds)


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    """A model in one run and world. Entity IDs may be reused across runs."""

    run_id: str
    world_name: str
    entity_id: int
    name: str

    def __post_init__(self) -> None:
        _required_text("run_id", self.run_id)
        _required_text("world_name", self.world_name)
        _nonnegative_int("entity_id", self.entity_id)
        _required_text("name", self.name)


@dataclass(frozen=True, slots=True)
class CartesianPosition:
    """Cartesian coordinates in metres, expressed in the reference frame."""

    x: float
    y: float
    z: float

    def __post_init__(self) -> None:
        for field in ("x", "y", "z"):
            _finite_number(field, getattr(self, field))


@dataclass(frozen=True, slots=True)
class QuaternionOrientation:
    """Unit quaternion (x, y, z, w) rotating body-frame vectors into the reference frame."""

    x: float
    y: float
    z: float
    w: float

    def __post_init__(self) -> None:
        for field in ("x", "y", "z", "w"):
            _finite_number(field, getattr(self, field))
        norm = math.hypot(self.x, self.y, self.z, self.w)
        if not math.isclose(norm, 1.0, rel_tol=0.0, abs_tol=1e-6):
            raise InvalidRecordError("orientation must be a unit quaternion")


@dataclass(frozen=True, slots=True)
class CoordinateFrame:
    """Names the right-handed reference frame and the body frame being described."""

    reference: str
    body: str

    def __post_init__(self) -> None:
        _required_text("reference frame", self.reference)
        _required_text("body frame", self.body)


@dataclass(frozen=True, slots=True)
class PoseSample:
    """One model pose at a simulation timestamp, with optional observed fields."""

    model: ModelIdentity
    timestamp: SimulationTimestamp
    frame: CoordinateFrame
    position: CartesianPosition | None = None
    orientation: QuaternionOrientation | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.model, ModelIdentity):
            raise InvalidRecordError("model must be a ModelIdentity")
        if not isinstance(self.timestamp, SimulationTimestamp):
            raise InvalidRecordError("timestamp must be a SimulationTimestamp")
        if not isinstance(self.frame, CoordinateFrame):
            raise InvalidRecordError("frame must be a CoordinateFrame")
        if self.position is not None and not isinstance(self.position, CartesianPosition):
            raise InvalidRecordError("position must be a CartesianPosition or None")
        if self.orientation is not None and not isinstance(self.orientation, QuaternionOrientation):
            raise InvalidRecordError("orientation must be a QuaternionOrientation or None")
        if self.position is None and self.orientation is None:
            raise InvalidRecordError("a pose sample must contain position or orientation")


@dataclass(frozen=True, slots=True)
class SimulationStatistics:
    """One world's statistics. None denotes an unavailable optional measurement."""

    timestamp: SimulationTimestamp
    iterations: int | None = None
    paused: bool | None = None
    step_size_ns: int | None = None
    real_time_ns: int | None = None
    real_time_factor: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.timestamp, SimulationTimestamp):
            raise InvalidRecordError("timestamp must be a SimulationTimestamp")
        for field in ("iterations", "step_size_ns", "real_time_ns"):
            value = getattr(self, field)
            if value is not None:
                _nonnegative_int(field, value)
        if self.paused is not None and type(self.paused) is not bool:
            raise InvalidRecordError("paused must be a boolean or None")
        if self.real_time_factor is not None:
            _finite_number("real_time_factor", self.real_time_factor)
            if self.real_time_factor < 0:
                raise InvalidRecordError("real_time_factor must be nonnegative")
