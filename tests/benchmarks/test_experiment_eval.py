"""Deterministic tests for simulator-independent experiment evaluation."""

from dataclasses import FrozenInstanceError, replace
import json
import unittest

from benchmark_experiments.evaluation import compare_paired, describe, summarize
from benchmark_experiments.records import (
    EvaluationResult,
    ExperimentConfig,
    ExperimentRun,
    JsonObject,
    SeedManifest,
)


def config(algorithm="candidate", seeds=None):
    return ExperimentConfig(
        experiment_id="toy-study", algorithm_id=algorithm, benchmark_id="synthetic",
        seeds=seeds or SeedManifest(training=(1,), validation=(2,), test=(10, 11)),
    )


class ExperimentRecordTests(unittest.TestCase):
    def test_manifests_snapshot_and_separate_seed_sets(self):
        training = [0, 1]
        manifest = SeedManifest(training=training, validation=(2,), test=(3, 4))
        training.append(3)
        self.assertEqual(manifest.for_split("training"), (0, 1))
        self.assertEqual(manifest.for_split("validation"), (2,))
        self.assertEqual(manifest.for_split("test"), (3, 4))
        with self.assertRaises(FrozenInstanceError):
            manifest.test = (9,)

    def test_invalid_seed_sets_and_split(self):
        for fields in ({"training": (0, 0)}, {"training": (1,), "test": (1,)},
                       {"validation": (2,), "test": (2,)}, {"test": (True,)}, {"test": (-1,)}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                SeedManifest(**fields)
        with self.assertRaises(ValueError):
            SeedManifest().for_split("tuning")

    def test_configuration_freezes_nested_parameters(self):
        parameters = {"levels": [{"scale": 2, "shuffle": False}], "optional": None}
        configuration = replace(config(), parameters=JsonObject(parameters))
        parameters["levels"][0]["scale"] = 10
        retrieved = configuration.parameters.to_dict()
        retrieved["levels"][0]["scale"] = 20
        self.assertEqual(configuration.parameters.to_dict()["levels"][0]["scale"], 2)
        with self.assertRaises(FrozenInstanceError):
            configuration.algorithm_id = "changed"

    def test_invalid_configuration_and_metadata(self):
        for fields in ({"experiment_id": " "}, {"algorithm_id": ""}, {"benchmark_id": ""},
                       {"seeds": (1, 2)}, {"parameters": {}}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(config(), **fields)
        for value in ({"x": {"y": float("nan")}}, {"x": {0: "coerced key"}}, {"x": object()}, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                JsonObject(value)

    def test_run_validates_membership_and_duplicates(self):
        valid = EvaluationResult("test", 10, "completed", score=0, success=False)
        for records in ((valid, valid), (replace(valid, split="validation"),), (replace(valid, seed=12),)):
            with self.subTest(records=records), self.assertRaises(ValueError):
                ExperimentRun("first", config(), "completed", evaluations=records)

    def test_invalid_result_values(self):
        row = EvaluationResult("test", 10, "completed")
        for fields in ({"status": "missing"}, {"score": True}, {"score": float("inf")},
                       {"execution_seconds": -0.1}, {"success": 0}, {"detail": " "}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(row, **fields)
        with self.assertRaises(ValueError):
            ExperimentRun("bad", config(), "failed", execution_seconds=float("nan"))

    def test_json_round_trip_preserves_failed_and_partial_records(self):
        run = ExperimentRun(
            "failed-run", replace(config(), parameters=JsonObject({"size": [2, 3]})),
            "failed", execution_seconds=0, reproducibility=JsonObject({"python": "3.12.3"}),
            detail="worker failed",
            evaluations=(
                EvaluationResult("test", 10, "completed", score=0, success=False, execution_seconds=0),
                EvaluationResult("test", 11, "incomplete", detail="partial", score=None),
            ),
        )
        wire = run.to_json()
        parsed = json.loads(wire)
        self.assertEqual(parsed["schema_version"], 1)
        self.assertIs(parsed["evaluations"][0]["success"], False)
        self.assertEqual(parsed["evaluations"][0]["score"], 0.0)
        self.assertIsNone(parsed["evaluations"][1]["score"])
        self.assertEqual(ExperimentRun.from_json(wire), run)
        for payload in (parsed | {"schema_version": 2}, parsed | {"schema_version": True}, []):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                ExperimentRun.from_json(json.dumps(payload))


class DescriptiveEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.candidate = ExperimentRun(
            "candidate-run", config(seeds=SeedManifest(test=(10, 11, 12, 13, 14, 15))), "incomplete",
            evaluations=(
                EvaluationResult("test", 10, "completed", score=0, success=False),
                EvaluationResult("test", 11, "completed", score=4, success=True),
                EvaluationResult("test", 12, "failed", score=99, detail="partial score"),
                EvaluationResult("test", 13, "incomplete"),
                EvaluationResult("test", 15, "completed"),
            ),
        )
        self.reference = ExperimentRun(
            "reference-run", config("reference", SeedManifest(test=(15, 14, 13, 12, 11, 10))), "completed",
            evaluations=(
                EvaluationResult("test", 11, "completed", score=1),
                EvaluationResult("test", 10, "completed", score=2),
                EvaluationResult("test", 12, "completed", score=5),
                EvaluationResult("test", 13, "failed"),
                EvaluationResult("test", 14, "completed", score=1),
                EvaluationResult("test", 15, "completed", score=2),
            ),
        )

    def test_descriptive_statistics_singleton_and_empty(self):
        self.assertIsNone(describe(iter(())))
        result = describe([0])
        self.assertEqual((result.count, result.mean, result.population_stddev), (1, 0.0, 0.0))

    def test_summary_counts_failed_incomplete_and_missing(self):
        summary = summarize(self.candidate)
        self.assertEqual((summary.expected_count, summary.completed_count, summary.failed_count,
                          summary.incomplete_count, summary.missing_count), (6, 3, 1, 1, 1))
        self.assertEqual((summary.scores.count, summary.scores.mean, summary.scores.population_stddev,
                          summary.scores.minimum, summary.scores.maximum), (2, 2.0, 2.0, 0.0, 4.0))
        self.assertEqual((summary.success_count, summary.success_observed_count, summary.success_rate), (1, 2, 0.5))

    def test_empty_split_reports_no_scores_or_success_rate(self):
        summary = summarize(self.candidate, "validation")
        self.assertEqual(summary.expected_count, 0)
        self.assertIsNone(summary.scores)
        self.assertIsNone(summary.success_rate)

    def test_pairs_follow_declared_order_and_keep_unavailable_cases(self):
        comparison = compare_paired(self.candidate, self.reference)
        self.assertEqual([pair.seed for pair in comparison.pairs], [10, 11, 12, 13, 14, 15])
        self.assertEqual([pair.difference for pair in comparison.pairs], [-2.0, 3.0, None, None, None, None])
        self.assertEqual([pair.candidate_status for pair in comparison.pairs],
                         ["completed", "completed", "failed", "incomplete", "missing", "completed"])
        self.assertEqual(comparison.pairs[2].candidate_score, 99.0)
        self.assertEqual(comparison.differences.mean, 0.5)
        self.assertEqual(comparison.differences.population_stddev, 2.5)

    def test_no_eligible_pairs_preserves_rows(self):
        failed = replace(self.candidate, status="failed", evaluations=())
        comparison = compare_paired(failed, self.reference)
        self.assertEqual(len(comparison.pairs), 6)
        self.assertTrue(all(row.candidate_status == "missing" for row in comparison.pairs))
        self.assertIsNone(comparison.differences)

    def test_pairing_rejects_incompatible_experiments_and_seed_sets(self):
        for configuration in (config("reference"), replace(self.reference.configuration, benchmark_id="different"),
                              replace(self.reference.configuration, experiment_id="different")):
            with self.subTest(configuration=configuration), self.assertRaises(ValueError):
                compare_paired(self.candidate, ExperimentRun("other", configuration, "incomplete"))
