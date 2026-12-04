"""Analyze positive-only contact records from passive geometric fixtures."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import sqrt

from ..errors import InvalidRecordError
from ..state import _finite_number, _nonnegative_int, _required_text
from .measurement_metrics import ContactEvent


@dataclass(frozen=True, slots=True)
class ContactObservation:
    """One positive collision pair sample, allowing missing identity or time."""

    collision_a: str | None
    collision_b: str | None
    simulation_time_ns: int | None

    def __post_init__(self) -> None:
        for name in ("collision_a", "collision_b"):
            if (value := getattr(self, name)) is not None:
                _required_text(name, value)
        if self.simulation_time_ns is not None:
            _nonnegative_int("contact timestamp", self.simulation_time_ns)

    @property
    def pair(self) -> tuple[str, str] | None:
        if self.collision_a is None or self.collision_b is None or self.collision_a == self.collision_b:
            return None
        first, second = sorted((self.collision_a, self.collision_b))
        return first, second


@dataclass(frozen=True, slots=True)
class PositiveContactTrace:
    expected_pair_samples: int
    other_pair_samples: int
    missing_pair_samples: int
    missing_timestamp_samples: int
    timestamps_ns: tuple[int, ...]
    occurrence: ContactEvent | None

    @property
    def first_seen_ns(self) -> int | None:
        return min(self.timestamps_ns, default=None)

    @property
    def last_seen_ns(self) -> int | None:
        return max(self.timestamps_ns, default=None)


def positive_contact_trace(observations: Iterable[ContactObservation], collision_a: str,
                           collision_b: str) -> PositiveContactTrace:
    """Report positive evidence of a pair without inferring transitions from silence."""
    for name in (collision_a, collision_b):
        _required_text("expected collision", name)
    if collision_a == collision_b:
        raise InvalidRecordError("Expected two distinct collision names")
    pair = tuple(sorted((collision_a, collision_b)))
    expected = other = unknown_pair = unknown_time = 0
    timestamps = []
    for observation in observations:
        if not isinstance(observation, ContactObservation):
            raise InvalidRecordError("Expected a contact observation")
        stamp = observation.simulation_time_ns
        unknown_time += stamp is None
        if observation.pair is None:
            unknown_pair += 1
        elif observation.pair == pair:
            expected += 1
            if stamp is not None:
                timestamps.append(stamp)
        else:
            other += 1
    occurrence = ContactEvent("pair-observed", *pair, None, None, "measured") if expected else None
    return PositiveContactTrace(expected, other, unknown_pair, unknown_time, tuple(timestamps), occurrence)


def ideal_drop_time_ns(start_center_m: float, contact_center_m: float, gravity_m_s2: float) -> int:
    """Rounded analytic first-touch time for a vertical drop from rest."""
    for value in (start_center_m, contact_center_m, gravity_m_s2):
        _finite_number("drop parameter", value)
    if gravity_m_s2 <= 0 or start_center_m <= contact_center_m:
        raise InvalidRecordError("Drop needs positive gravity magnitude and clearance")
    return round(sqrt(2 * (start_center_m - contact_center_m) / gravity_m_s2) * 1e9)


def observed_span(values: Iterable[int | float | None]) -> int | float | None:
    """Range with all planned observations available and at least two observations."""
    rows = tuple(values)
    if len(rows) < 2 or any(value is None for value in rows):
        return None
    for value in rows:
        _finite_number("span input", value)
    return max(rows) - min(rows)
