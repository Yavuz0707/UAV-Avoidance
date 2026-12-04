"""Sample scalar potentials and describe their one-dimensional geometry."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

type Field = Callable[[NDArray[np.float64]], ArrayLike]


def _finite(name: str, value: Real) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite real number")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be a finite real number") from error
    if not isfinite(number):
        raise ValueError(f"{name} must be a finite real number")
    return number


@dataclass(frozen=True, slots=True)
class Grid:
    """A closed interval sampled uniformly, including both endpoints."""

    lower: float
    upper: float
    points: int

    def __post_init__(self) -> None:
        lower, upper = _finite("lower", self.lower), _finite("upper", self.upper)
        if upper <= lower or not isfinite(upper - lower):
            raise ValueError("interval must have a positive finite width")
        if type(self.points) is not int or self.points < 3:
            raise ValueError("points must be an integer of at least three")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)


@dataclass(frozen=True, slots=True)
class SampleExtremum:
    x: float
    value: float
    at_boundary: bool


@dataclass(frozen=True, slots=True)
class IntervalBand:
    lower: float
    upper: float


@dataclass(frozen=True, slots=True)
class LocalExtremum:
    kind: Literal["minimum", "maximum"]
    band: IntervalBand
    value: float


@dataclass(frozen=True, slots=True)
class FieldDiagnostics:
    grid: Grid
    nominal_spacing: float
    dtype: str
    machine_epsilon: float
    value_tolerance: float
    gradient_tolerance: float
    sampled_minimum: SampleExtremum
    sampled_maximum: SampleExtremum
    local_extrema: tuple[LocalExtremum, ...]
    flat_bands: tuple[IntervalBand, ...]
    near_zero_gradient_bands: tuple[IntervalBand, ...]
    gradient_sign_change_brackets: tuple[IntervalBand, ...]
    max_gradient_error: float | None


def _sample(field: Field, x: NDArray[np.float64], name: str) -> NDArray[np.float64]:
    if not callable(field):
        raise ValueError(f"{name} must be callable")
    values = np.asarray(field(x))
    if values.shape != x.shape or values.dtype.kind not in "fiu":
        raise ValueError(f"{name} must return one real value per grid point")
    with np.errstate(over="ignore", invalid="ignore"):
        samples = values.astype(np.float64)
    if not np.all(np.isfinite(samples)):
        raise ValueError(f"{name} must return finite values")
    return samples


def _runs(mask: NDArray[np.bool_]) -> Iterator[tuple[int, int]]:
    """Yield inclusive index ranges for contiguous true samples."""
    borders = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    for first, after in zip(borders[::2], borders[1::2], strict=True):
        yield int(first), int(after) - 1


def _band(x: NDArray[np.float64], start: int, end: int) -> IntervalBand:
    return IntervalBand(float(x[start]), float(x[end]))


def _sample_extremum(x: NDArray[np.float64], values: NDArray[np.float64], index: int) -> SampleExtremum:
    return SampleExtremum(float(x[index]), float(values[index]), index in (0, len(x) - 1))


def _local_extrema(
    x: NDArray[np.float64], values: NDArray[np.float64], signs: NDArray[np.float64],
    flat_runs: tuple[tuple[int, int], ...],
) -> tuple[LocalExtremum, ...]:
    extrema = []
    for index in np.flatnonzero(signs[:-1] * signs[1:] < 0) + 1:
        kind = "minimum" if signs[index] > 0 else "maximum"
        extrema.append(LocalExtremum(kind, _band(x, index, index), float(values[index])))
    for first, last in flat_runs:
        if first == 0 or last == len(signs) - 1 or signs[first - 1] * signs[last + 1] >= 0:
            continue
        segment = values[first:last + 2]
        kind = "minimum" if signs[last + 1] > 0 else "maximum"
        value = np.min(segment) if kind == "minimum" else np.max(segment)
        extrema.append(LocalExtremum(kind, _band(x, first, last + 1), float(value)))
    return tuple(sorted(extrema, key=lambda point: point.band.lower))


def diagnose(
    field: Field, grid: Grid, *, analytic_derivative: Field | None = None,
    value_tolerance: float = 1e-12, gradient_tolerance: float = 1e-6,
) -> FieldDiagnostics:
    """Report grid extrema, flat bands, and numerical stationarity indicators.

    The analytic derivative, when supplied, measures numerical error and does
    not determine the extrema or stationary candidates.
    """
    value_tolerance = _finite("value_tolerance", value_tolerance)
    gradient_tolerance = _finite("gradient_tolerance", gradient_tolerance)
    if min(value_tolerance, gradient_tolerance) < 0:
        raise ValueError("tolerances must be nonnegative")

    x = np.linspace(grid.lower, grid.upper, grid.points, dtype=np.float64)
    if not np.all(np.diff(x) > 0):
        raise ValueError("interval does not resolve distinct float64 grid points")
    x.setflags(write=False)
    values = _sample(field, x, "field")
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        gradient = np.gradient(values, x, edge_order=2)
        differences = np.diff(values)
    if not np.all(np.isfinite(gradient)) or not np.all(np.isfinite(differences)):
        raise ValueError("grid and field values must yield finite numerical differences")

    flat = np.abs(differences) <= value_tolerance
    flat_runs = tuple(_runs(flat))
    signs = np.where(flat, 0, np.sign(differences))
    near_zero = np.abs(gradient[1:-1]) <= gradient_tolerance
    slope_sign = np.where(np.abs(gradient) <= gradient_tolerance, 0, np.sign(gradient))
    sign_changes = np.flatnonzero(slope_sign[:-1] * slope_sign[1:] < 0)

    error = None
    if analytic_derivative is not None:
        analytic = _sample(analytic_derivative, x, "analytic derivative")
        with np.errstate(over="ignore"):
            error = _finite("maximum gradient error", np.max(np.abs(gradient - analytic)))

    return FieldDiagnostics(
        grid=grid,
        nominal_spacing=(grid.upper - grid.lower) / (grid.points - 1),
        dtype=str(x.dtype),
        machine_epsilon=float(np.finfo(np.float64).eps),
        value_tolerance=value_tolerance,
        gradient_tolerance=gradient_tolerance,
        sampled_minimum=_sample_extremum(x, values, int(np.argmin(values))),
        sampled_maximum=_sample_extremum(x, values, int(np.argmax(values))),
        local_extrema=_local_extrema(x, values, signs, flat_runs),
        flat_bands=tuple(_band(x, first, last + 1) for first, last in flat_runs),
        near_zero_gradient_bands=tuple(_band(x, first + 1, last + 1) for first, last in _runs(near_zero)),
        gradient_sign_change_brackets=tuple(_band(x, int(i), int(i) + 1) for i in sign_changes),
        max_gradient_error=error,
    )
