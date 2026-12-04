"""Descriptive and paired evaluation for recorded benchmark runs."""

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import mean, pstdev
from typing import Literal

from .records import EvaluationResult, ExperimentRun, Split, Status, _finite


@dataclass(frozen=True, slots=True)
class ScalarStatistics:
    count: int
    mean: float
    population_stddev: float
    minimum: float
    maximum: float


def describe(values: Iterable[float]) -> ScalarStatistics | None:
    """Describe finite values. An empty iterable has no statistics."""
    sample = [_finite(value) for value in values]
    if not sample:
        return None
    return ScalarStatistics(len(sample), mean(sample), pstdev(sample), min(sample), max(sample))


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    split: Split
    expected_count: int
    completed_count: int
    failed_count: int
    incomplete_count: int
    missing_count: int
    scores: ScalarStatistics | None
    success_count: int
    success_observed_count: int
    success_rate: float | None


def _rows_for_split(run: ExperimentRun, split: Split) -> dict[int, EvaluationResult]:
    return {row.seed: row for row in run.evaluations if row.split == split}


def summarize(run: ExperimentRun, split: Split = "test") -> EvaluationSummary:
    """Count all outcome statuses and describe completed measurements."""
    expected = len(run.configuration.seeds.for_split(split))
    rows = _rows_for_split(run, split)
    completed = [row for row in rows.values() if row.status == "completed"]
    success = [row.success for row in completed if row.success is not None]
    return EvaluationSummary(
        split=split,
        expected_count=expected,
        completed_count=len(completed),
        failed_count=sum(row.status == "failed" for row in rows.values()),
        incomplete_count=sum(row.status == "incomplete" for row in rows.values()),
        missing_count=expected - len(rows),
        scores=describe(row.score for row in completed if row.score is not None),
        success_count=sum(success),
        success_observed_count=len(success),
        success_rate=mean(success) if success else None,
    )


@dataclass(frozen=True, slots=True)
class PairedResult:
    seed: int
    candidate_status: Status | Literal["missing"]
    reference_status: Status | Literal["missing"]
    candidate_score: float | None
    reference_score: float | None
    difference: float | None


@dataclass(frozen=True, slots=True)
class PairedComparison:
    split: Split
    candidate_run_id: str
    reference_run_id: str
    pairs: tuple[PairedResult, ...]
    differences: ScalarStatistics | None


def _pair(seed: int, candidate: EvaluationResult | None, reference: EvaluationResult | None) -> PairedResult:
    candidate_status = candidate.status if candidate is not None else "missing"
    reference_status = reference.status if reference is not None else "missing"
    candidate_score = candidate.score if candidate is not None else None
    reference_score = reference.score if reference is not None else None
    difference = None
    if candidate_status == reference_status == "completed" and candidate_score is not None and reference_score is not None:
        difference = candidate_score - reference_score
    return PairedResult(seed, candidate_status, reference_status, candidate_score, reference_score, difference)


def compare_paired(
    candidate: ExperimentRun, reference: ExperimentRun, split: Split = "test",
) -> PairedComparison:
    """Pair by declared seed and compute candidate minus reference for complete scores."""
    left, right = candidate.configuration, reference.configuration
    seeds = left.seeds.for_split(split)
    if (left.experiment_id, left.benchmark_id) != (right.experiment_id, right.benchmark_id):
        raise ValueError("paired runs require matching experiment and benchmark identities")
    if set(seeds) != set(right.seeds.for_split(split)):
        raise ValueError("paired runs require the same declared seeds for the selected split")

    candidate_rows = _rows_for_split(candidate, split)
    reference_rows = _rows_for_split(reference, split)
    pairs = tuple(_pair(seed, candidate_rows.get(seed), reference_rows.get(seed)) for seed in seeds)
    return PairedComparison(
        split, candidate.run_id, reference.run_id, pairs,
        describe(pair.difference for pair in pairs if pair.difference is not None),
    )
