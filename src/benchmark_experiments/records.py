"""Immutable experiment records and their versioned JSON representation."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
import json
from math import isfinite
from numbers import Real
from typing import Literal

type Split = Literal["training", "validation", "test"]
type Status = Literal["completed", "failed", "incomplete"]

SPLITS: tuple[Split, ...] = ("training", "validation", "test")
_STATUSES = ("completed", "failed", "incomplete")
SCHEMA_VERSION = 1


def _check_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonblank string")


def _check_seed(seed: int) -> None:
    if type(seed) is not int or seed < 0:
        raise ValueError("seeds must be nonnegative integers")


def _check_status(status: Status) -> None:
    if status not in _STATUSES:
        raise ValueError(f"invalid outcome status: {status!r}")


def _finite(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("expected a finite real number")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError("expected a finite real number") from error
    if not isfinite(number):
        raise ValueError("expected a finite real number")
    return number


def _duration(value: float | None) -> float | None:
    if value is None:
        return None
    seconds = _finite(value)
    if seconds < 0:
        raise ValueError("duration must be nonnegative")
    return seconds


def _check_json_keys(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON object keys must be strings")
            _check_json_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_json_keys(item)


@dataclass(frozen=True, slots=True, init=False)
class JsonObject:
    """An immutable snapshot of JSON-compatible settings or metadata."""

    _json: str

    def __init__(self, values: Mapping[str, object]) -> None:
        if not isinstance(values, Mapping):
            raise ValueError("expected a JSON object")
        data = dict(values)
        try:
            # Encode first so invalid values and cyclic inputs fail before key traversal.
            encoded = json.dumps(data, sort_keys=True, allow_nan=False)
            _check_json_keys(data)
        except (TypeError, ValueError) as error:
            raise ValueError("expected a JSON object with string keys and finite values") from error
        object.__setattr__(self, "_json", encoded)

    def to_dict(self) -> dict:
        """Return a fresh JSON object that can be edited independently."""
        return json.loads(self._json)


@dataclass(frozen=True, slots=True)
class SeedManifest:
    """Disjoint seed sets with a declared order within each split."""

    training: tuple[int, ...] = ()
    validation: tuple[int, ...] = ()
    test: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        seen = set()
        for split in SPLITS:
            seeds = self.for_split(split)
            if not isinstance(seeds, (tuple, list)):
                raise ValueError(f"{split} seeds must be a sequence")
            for seed in seeds:
                _check_seed(seed)
                if seed in seen:
                    raise ValueError(f"seed {seed} is duplicated within or across splits")
                seen.add(seed)
            object.__setattr__(self, split, tuple(seeds))

    def for_split(self, split: Split) -> tuple[int, ...]:
        if split not in SPLITS:
            raise ValueError(f"unknown split: {split!r}")
        return getattr(self, split)


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentConfig:
    """Predeclared experiment, benchmark, algorithm, and settings."""

    experiment_id: str
    benchmark_id: str
    algorithm_id: str
    seeds: SeedManifest
    parameters: JsonObject = field(default_factory=lambda: JsonObject({}))

    def __post_init__(self) -> None:
        for name in ("experiment_id", "benchmark_id", "algorithm_id"):
            _check_text(name, getattr(self, name))
        if not isinstance(self.seeds, SeedManifest) or not isinstance(self.parameters, JsonObject):
            raise ValueError("configuration requires a SeedManifest and JsonObject parameters")


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """One recorded outcome. Unknown measurements use None."""

    split: Split
    seed: int
    status: Status
    score: float | None = None
    success: bool | None = None
    execution_seconds: float | None = None
    detail: str | None = None

    def __post_init__(self) -> None:
        if self.split not in SPLITS:
            raise ValueError(f"unknown split: {self.split!r}")
        _check_seed(self.seed)
        _check_status(self.status)
        if self.score is not None:
            object.__setattr__(self, "score", _finite(self.score))
        if self.success is not None and type(self.success) is not bool:
            raise ValueError("success must be a boolean or None")
        object.__setattr__(self, "execution_seconds", _duration(self.execution_seconds))
        if self.detail is not None:
            _check_text("detail", self.detail)


@dataclass(frozen=True, slots=True)
class ExperimentRun:
    """Recorded execution, including failed or incomplete runs and partial results."""

    run_id: str
    configuration: ExperimentConfig
    status: Status
    execution_seconds: float | None = None
    reproducibility: JsonObject = field(default_factory=lambda: JsonObject({}))
    evaluations: tuple[EvaluationResult, ...] = ()
    detail: str | None = None

    def __post_init__(self) -> None:
        _check_text("run_id", self.run_id)
        _check_status(self.status)
        if not isinstance(self.configuration, ExperimentConfig) or not isinstance(self.reproducibility, JsonObject):
            raise ValueError("run requires an ExperimentConfig and JsonObject reproducibility metadata")
        object.__setattr__(self, "execution_seconds", _duration(self.execution_seconds))
        if self.detail is not None:
            _check_text("detail", self.detail)
        if not isinstance(self.evaluations, (tuple, list)):
            raise ValueError("evaluations must be a sequence of EvaluationResult records")
        seen = set()
        for row in self.evaluations:
            if not isinstance(row, EvaluationResult):
                raise ValueError("expected EvaluationResult records")
            key = (row.split, row.seed)
            if key in seen or row.seed not in self.configuration.seeds.for_split(row.split):
                raise ValueError(f"duplicate or undeclared evaluation: {key!r}")
            seen.add(key)
        object.__setattr__(self, "evaluations", tuple(self.evaluations))

    def to_json(self) -> str:
        """Serialize a run summary and its observations using schema version 1."""
        data = asdict(self)
        data["configuration"]["parameters"] = self.configuration.parameters.to_dict()
        data["reproducibility"] = self.reproducibility.to_dict()
        return json.dumps({"schema_version": SCHEMA_VERSION, **data}, indent=2, allow_nan=False)

    @classmethod
    def from_json(cls, serialized: str) -> "ExperimentRun":
        """Read and validate a versioned run summary."""
        data = json.loads(serialized)
        version = data.get("schema_version") if isinstance(data, dict) else None
        if type(version) is not int or version != SCHEMA_VERSION:
            raise ValueError("unsupported experiment schema version")
        del data["schema_version"]
        try:
            config = data.pop("configuration")
            config["parameters"] = JsonObject(config["parameters"])
            config["seeds"] = SeedManifest(**config["seeds"])
            data["reproducibility"] = JsonObject(data["reproducibility"])
            data["evaluations"] = tuple(EvaluationResult(**row) for row in data["evaluations"])
            return cls(configuration=ExperimentConfig(**config), **data)
        except (KeyError, TypeError) as error:
            raise ValueError("invalid experiment record") from error
