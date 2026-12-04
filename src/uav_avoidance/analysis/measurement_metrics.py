"""Offline measurement quality and physical error metrics for passive fixtures."""

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from math import dist, hypot, sqrt
from statistics import fmean
from typing import Literal

from benchmark_experiments.evaluation import ScalarStatistics, describe

from ..errors import InvalidRecordError
from ..state import CartesianPosition, PoseSample, _finite_number, _nonnegative_int, _required_text
from .physics_validation import timestamp_audit

type Unit = Literal["count", "ns", "m", "m/s^2", "rad", "1"]
type Provenance = Literal["measured", "inferred", "unavailable"]
type Outcome = Literal["completed", "failed", "incomplete"]
UNITS = ("count", "ns", "m", "m/s^2", "rad", "1")
SCHEMA_VERSION = 1


def _unit(unit: Unit) -> None:
    if unit not in UNITS:
        raise InvalidRecordError(f"Unsupported measurement unit: {unit!r}")


@dataclass(frozen=True, slots=True)
class Measurement:
    """A scalar with a stable metric name, explicit unit, and evidence provenance."""

    name: str
    unit: Unit
    value: int | float | None
    provenance: Provenance

    def __post_init__(self) -> None:
        _required_text("measurement name", self.name)
        _unit(self.unit)
        if self.provenance not in ("measured", "inferred", "unavailable"):
            raise InvalidRecordError("Invalid measurement provenance")
        if (self.value is None) != (self.provenance == "unavailable"):
            raise InvalidRecordError("Only an unavailable measurement has a null value")
        if self.value is not None:
            if self.unit in ("count", "ns"):
                _nonnegative_int(self.name, self.value)
            else:
                _finite_number(self.name, self.value)


def _metric(name: str, unit: Unit, value: int | float | None,
            provenance: Provenance = "inferred") -> Measurement:
    return Measurement(name, unit, value, "unavailable" if value is None else provenance)


@dataclass(frozen=True, slots=True)
class ContactEvent:
    """One independently labeled contact interval. Either time boundary may be unknown."""

    event_id: str
    object_a: str
    object_b: str
    start_ns: int | None
    end_ns: int | None
    provenance: Literal["measured", "inferred"]

    def __post_init__(self) -> None:
        for name in ("event_id", "object_a", "object_b"):
            _required_text(name, getattr(self, name))
        if self.object_a == self.object_b:
            raise InvalidRecordError("A contact event requires two distinct objects")
        if self.provenance not in ("measured", "inferred"):
            raise InvalidRecordError("Invalid contact provenance")
        for name in ("start_ns", "end_ns"):
            if (value := getattr(self, name)) is not None:
                _nonnegative_int(name, value)
        if self.start_ns is not None and self.end_ns is not None and self.end_ns < self.start_ns:
            raise InvalidRecordError("Contact end precedes contact start")

    @property
    def duration_ns(self) -> int | None:
        if self.start_ns is None or self.end_ns is None:
            return None
        return self.end_ns - self.start_ns


@dataclass(frozen=True, slots=True)
class Tolerance:
    """Inclusive limits for one named metric in its own unit."""

    name: str
    unit: Unit
    lower: int | float | None = None
    upper: int | float | None = None

    def __post_init__(self) -> None:
        if self.lower is None and self.upper is None:
            raise InvalidRecordError("Declare at least one tolerance bound")
        for value in (self.lower, self.upper):
            _metric(self.name, self.unit, value)
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise InvalidRecordError("Tolerance lower bound exceeds upper bound")

    def evaluate(self, measurement: Measurement | None) -> str:
        if measurement is None:
            return "unavailable"
        if (measurement.name, measurement.unit) != (self.name, self.unit):
            raise InvalidRecordError("Tolerance and measurement identity or unit differs")
        value = measurement.value
        if value is None:
            return "unavailable"
        if (self.lower is not None and value < self.lower
                or self.upper is not None and value > self.upper):
            return "failed"
        return "passed"


def _unique(rows: tuple, cls: type, key: str) -> None:
    if not all(isinstance(row, cls) for row in rows):
        raise InvalidRecordError(f"Expected {cls.__name__} records")
    if len({getattr(row, key) for row in rows}) != len(rows):
        raise InvalidRecordError(f"Duplicate {cls.__name__} identity")


@dataclass(frozen=True, slots=True)
class MeasurementReport:
    """Versioned summary that retains source outcome separately from tolerance checks."""

    run_id: str
    source_outcome: Outcome
    measurements: tuple[Measurement, ...]
    tolerances: tuple[Tolerance, ...] = ()
    contacts: tuple[ContactEvent, ...] | None = None

    def __post_init__(self) -> None:
        _required_text("run_id", self.run_id)
        if self.source_outcome not in ("completed", "failed", "incomplete"):
            raise InvalidRecordError("Invalid source outcome")
        for name, cls, key in (("measurements", Measurement, "name"), ("tolerances", Tolerance, "name"),
                               ("contacts", ContactEvent, "event_id")):
            rows = getattr(self, name)
            if rows is None and name == "contacts":
                continue
            if not isinstance(rows, (tuple, list)):
                raise InvalidRecordError(f"Expected a sequence for {name}")
            frozen = tuple(rows)
            _unique(frozen, cls, key)
            object.__setattr__(self, name, frozen)
        # Validate that tolerance units agree with any corresponding metrics.
        self.checks()

    def checks(self) -> dict[str, str]:
        metrics = {row.name: row for row in self.measurements}
        return {rule.name: rule.evaluate(metrics.get(rule.name)) for rule in self.tolerances}

    def to_json(self) -> str:
        data = {"schema_version": SCHEMA_VERSION, **asdict(self), "checks": self.checks()}
        return json.dumps(data, allow_nan=False, indent=2) + "\n"

    @classmethod
    def from_json(cls, payload: str) -> "MeasurementReport":
        try:
            data = json.loads(payload)
            if not isinstance(data, dict) or set(data) != {
                    "schema_version", "run_id", "source_outcome", "measurements", "tolerances", "contacts", "checks"}:
                raise InvalidRecordError("Invalid measurement report fields")
            version = data["schema_version"]
            if type(version) is not int or version != SCHEMA_VERSION:
                raise InvalidRecordError("Unsupported measurement report version")
            contacts = data["contacts"]
            for rows in (data["measurements"], data["tolerances"], () if contacts is None else contacts):
                if not isinstance(rows, (tuple, list)):
                    raise InvalidRecordError("Expected JSON arrays for report records")
            report = cls(
                data["run_id"], data["source_outcome"],
                tuple(Measurement(**row) for row in data["measurements"]),
                tuple(Tolerance(**row) for row in data["tolerances"]),
                None if contacts is None else tuple(ContactEvent(**row) for row in contacts),
            )
            if report.checks() != data["checks"]:
                raise InvalidRecordError("Serialized tolerance results disagree with measurements")
            return report
        except (TypeError, json.JSONDecodeError) as error:
            raise InvalidRecordError("Malformed measurement report JSON") from error


def contact_metrics(events: Iterable[ContactEvent] | None) -> tuple[Measurement, ...]:
    """Describe supplied episodes without reconstructing boundaries or merging overlaps."""
    rows = None if events is None else tuple(events)
    if rows is not None:
        _unique(rows, ContactEvent, "event_id")
    result = []
    for source in ("measured", "inferred"):
        group = [] if rows is None else [row for row in rows if row.provenance == source]
        durations = [row.duration_ns for row in group if row.duration_ns is not None]
        prefix = "contact.observed" if source == "measured" else "contact.inferred"
        result.extend((
            _metric(f"{prefix}.events", "count", len(group) if rows is not None else None, source),
            _metric(f"{prefix}.bounded_events", "count", len(durations) if rows is not None else None),
            _metric(f"{prefix}.unbounded_events", "count",
                    len(group) - len(durations) if rows is not None else None),
            _metric(f"{prefix}.duration_sum", "ns", sum(durations) if durations else None),
            _metric(f"{prefix}.duration_max", "ns", max(durations, default=None)),
        ))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SamplingWindow:
    """Inclusive expected schedule with an explicit origin and fixed period."""

    start_ns: int
    end_ns: int
    step_ns: int

    def __post_init__(self) -> None:
        for name in ("start_ns", "end_ns", "step_ns"):
            _nonnegative_int(name, getattr(self, name))
        if (not self.step_ns or self.end_ns < self.start_ns
                or (self.end_ns - self.start_ns) % self.step_ns):
            raise InvalidRecordError("Expected a nonempty window with grid-aligned endpoints")


def timing_metrics(timestamps: Iterable[int | None] | None,
                   window: SamplingWindow, prefix: str) -> tuple[Measurement, ...]:
    """Measure coverage against declared slots, including the window edges."""
    _required_text("metric prefix", prefix)
    if not isinstance(window, SamplingWindow):
        raise InvalidRecordError("Expected a sampling window")
    stamps = None if timestamps is None else tuple(timestamps)
    count = (window.end_ns - window.start_ns) // window.step_ns + 1
    result = [_metric(f"{prefix}.expected_slots", "count", count)]
    names = ("observations", "missing_timestamps", "timestamp_completeness",
             "duplicate_observations", "backward_transitions",
             "off_grid_observations", "outside_window", "observed_slots", "missing_slots",
             "coverage", "max_observed_gap")
    if stamps is None:
        values = (None,) * len(names)
    else:
        valid = [stamp for stamp in stamps if stamp is not None]
        for stamp in valid:
            _nonnegative_int("timestamp", stamp)
        audit = timestamp_audit(valid, window.step_ns)
        within = [stamp - window.start_ns for stamp in valid if window.start_ns <= stamp <= window.end_ns]
        slots = {offset for offset in within if offset % window.step_ns == 0}
        values = (len(stamps), len(stamps) - len(valid), len(valid) / len(stamps) if stamps else None,
                  audit["duplicate_observations"],
                  audit["backward_transitions"], sum(offset % window.step_ns != 0 for offset in within),
                  len(valid) - len(within), len(slots), count - len(slots), len(slots) / count,
                  audit["max_gap_ns"])
    for name, value in zip(names, values, strict=True):
        unit = {"coverage": "1", "timestamp_completeness": "1", "max_observed_gap": "ns"}.get(name, "count")
        provenance = "measured" if name == "observations" else "inferred"
        result.append(_metric(f"{prefix}.{name}", unit, value, provenance))
    return tuple(result)


def _descriptive(prefix: str, unit: Unit, stats: ScalarStatistics | None) -> tuple[Measurement, ...]:
    return tuple(_metric(f"{prefix}.{label}", unit, getattr(stats, field) if stats else None)
                 for label, field in (("mean", "mean"), ("population_sd", "population_stddev"),
                                      ("min", "minimum"), ("max", "maximum")))


def stationary_metrics(poses: Iterable[PoseSample] | None, reference: CartesianPosition,
                       prefix: str) -> tuple[Measurement, ...]:
    """Compare observed positions with a declared reference in the same frame."""
    _required_text("metric prefix", prefix)
    if not isinstance(reference, CartesianPosition):
        raise InvalidRecordError("Expected a Cartesian position reference")
    rows = None if poses is None else tuple(poses)
    displacements = []
    if rows:
        if not all(isinstance(row, PoseSample) for row in rows):
            raise InvalidRecordError("Expected pose samples")
        identity = (rows[0].model, rows[0].frame)
        if any((row.model, row.frame) != identity for row in rows):
            raise InvalidRecordError("Stationarity requires the same model and frame")
        for row in rows:
            if (p := row.position) is not None:
                displacements.append(dist((p.x, p.y, p.z), (reference.x, reference.y, reference.z)))
    return (
        _metric(f"{prefix}.positions", "count", len(displacements) if rows is not None else None),
        _metric(f"{prefix}.missing_positions", "count",
                len(rows) - len(displacements) if rows is not None else None),
        *_descriptive(prefix, "m", describe(displacements)),
    )


def error_metrics(pairs: Iterable[tuple[float | None, float | None]] | None,
                  unit: Unit, prefix: str) -> tuple[Measurement, ...]:
    """Summarize signed residuals against paired analytic reference values."""
    _required_text("metric prefix", prefix)
    if unit not in ("m", "m/s^2", "rad", "1"):
        raise InvalidRecordError("Error summaries require a real-valued measurement unit")
    rows = None if pairs is None else tuple(pairs)
    errors = []
    for pair in rows or ():
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise InvalidRecordError("Expected a measured and reference value pair")
        measured, reference = pair
        for value in (measured, reference):
            if value is not None:
                _finite_number("error input", value)
        if measured is not None and reference is not None:
            errors.append(measured - reference)
    stats = describe(errors)
    return (
        _metric(f"{prefix}.pairs", "count", len(errors) if rows is not None else None),
        _metric(f"{prefix}.missing_pairs", "count", len(rows) - len(errors) if rows is not None else None),
        *_descriptive(prefix, unit, stats),
        _metric(f"{prefix}.mae", unit, fmean(map(abs, errors)) if errors else None),
        _metric(f"{prefix}.rmse", unit, hypot(*errors) / sqrt(len(errors)) if errors else None),
        _metric(f"{prefix}.max_abs", unit, max(map(abs, errors), default=None)),
    )
