"""Exercise the research report without learning or simulator dependencies."""

from copy import deepcopy
from dataclasses import replace
import json
import unittest

from benchmark_experiments.records import EvaluationResult, ExperimentConfig, ExperimentRun, JsonObject, SeedManifest
from benchmark_experiments.research_report import Measurement, build_report, comparable


def policy_record(name, algorithm, values, *, seed=None, seconds=None):
    manifest = SeedManifest(training=(seed,) if seed is not None else (), test=(100, 101))
    run = ExperimentRun(
        name, ExperimentConfig(
            experiment_id="saved-comparison", benchmark_id="CartPole-v1",
            algorithm_id=algorithm, seeds=manifest,
        ),
        "completed", execution_seconds=seconds,
        reproducibility=JsonObject({"checkpoint": {"sha256": name}, "actual_timesteps": 10}),
        evaluations=tuple(
            EvaluationResult("test", held_out, "completed", score=score)
            for held_out, score in zip(manifest.test, values, strict=True)
        ),
    )
    return json.loads(run.to_json())


class ConsolidatedReportTests(unittest.TestCase):
    def setUp(self):
        self.cartpole = {
            "runs": [
                {"role": "independent", "run": policy_record("training", "ppo", (9, 11), seed=42, seconds=4)},
                {"role": "same_seed_repeat", "run": policy_record("repeat", "ppo", (40, 40), seed=42, seconds=8),
                 "episode_records": {"ppo": [{"seed": 100, "terminated": False, "truncated": True}]}},
            ],
            "random_baseline": {"run": policy_record("baseline", "random", (1, 3))},
        }
        self.diagnostics = {
            "schema_version": 1,
            "runtime": {"numpy": "2.5.5"},
            "fields": {"square": {
                "grid": {"lower": -1.0, "upper": 1.0, "points": 3},
                "execution_seconds": 0.01, "max_gradient_error": 0.0,
                "near_zero_gradient_bands": [{"lower": 0.0, "upper": 0.0}],
            }},
        }

    def test_report_reuses_paired_statistics_and_excludes_repeat_from_aggregate(self):
        report = build_report(self.cartpole, self.diagnostics)
        policy = report["cartpole"]
        independent = policy["independent_training"]
        self.assertEqual(independent["run_count"], 1)
        self.assertEqual(independent["evaluation_run_means"]["mean"], 10)
        self.assertEqual(independent["paired_difference_run_means"]["mean"], 8)
        self.assertEqual(independent["cost"]["training_seconds"]["mean"], 4)
        self.assertEqual(policy["random_baseline"]["evaluation"]["scores"]["mean"], 2)
        self.assertEqual(policy["runs"][1]["role"], "same_seed_repeat")
        flags = policy["runs"][1]["episode_records"]["ppo"][0]
        self.assertIs(flags["terminated"], False)
        self.assertIs(flags["truncated"], True)
        field = report["scalar_diagnostics"]["fields"]["square"]
        self.assertEqual(field["diagnostics"], self.diagnostics["fields"]["square"])
        self.assertEqual(field["measurements"]["max_gradient_error"]["value"], 0.0)

    def test_missing_scores_timings_and_replay_remain_unknown(self):
        self.cartpole["runs"][0]["run"].update(status="incomplete", evaluations=[], execution_seconds=None)
        self.diagnostics["fields"]["square"].pop("max_gradient_error")
        report = build_report(self.cartpole, self.diagnostics)
        candidate = report["cartpole"]["runs"][0]
        self.assertEqual(candidate["evaluation"]["missing_count"], 2)
        self.assertIsNone(candidate["paired_against_random"]["differences"])
        self.assertIsNone(candidate["measurements"]["training_seconds"]["value"])
        self.assertIsNone(report["cartpole"]["independent_training"]["evaluation_run_means"])
        diagnostics = report["scalar_diagnostics"]
        self.assertIsNone(diagnostics["fields"]["square"]["measurements"]["max_gradient_error"]["value"])
        self.assertIsNone(diagnostics["numerical_replay_matches"])

    def test_incompatible_units_quantities_and_scopes_are_reported(self):
        metric = Measurement("wall_time", "seconds", "cartpole/training", 4)
        self.assertTrue(comparable(metric, replace(metric, value=None)))
        for other in (replace(metric, unit="milliseconds"), replace(metric, quantity="latency"),
                      replace(metric, scope="scalar_interval/square")):
            with self.subTest(other=other):
                self.assertFalse(comparable(metric, other))
        comparisons = build_report(self.cartpole, self.diagnostics)["comparability"]
        self.assertTrue(all(row["comparable"] for row in comparisons["ppo_random_return"]))
        self.assertTrue(all(not row["comparable"] for row in comparisons["cross_study"]))
        self.assertTrue(any(row["left"]["unit"] == row["right"]["unit"] for row in comparisons["cross_study"]))

    def test_replay_ignores_wall_time_and_detects_numerical_changes(self):
        repeat = deepcopy(self.diagnostics)
        repeat["fields"]["square"]["execution_seconds"] = 2
        self.assertTrue(build_report(self.cartpole, self.diagnostics, diagnostics_replay=repeat)
                        ["scalar_diagnostics"]["numerical_replay_matches"])
        repeat["fields"]["square"]["max_gradient_error"] = 1e-6
        self.assertFalse(build_report(self.cartpole, self.diagnostics, diagnostics_replay=repeat)
                         ["scalar_diagnostics"]["numerical_replay_matches"])

    def test_repeat_evidence_is_linked_by_checkpoint_and_seed(self):
        repeat = {"runs": [{
            "seed": 42, "training": {"checkpoint": {"sha256": "repeat"}},
            "policy_tensors_match_original": True, "checkpoint_bytes_match_original": False,
        }]}
        runs = build_report(self.cartpole, self.diagnostics, ppo_reproducibility=repeat)["cartpole"]["runs"]
        self.assertIsNone(runs[0]["repeat_evidence"])
        self.assertIs(runs[1]["repeat_evidence"]["policy_tensors_match_original"], True)
        self.assertIs(runs[1]["repeat_evidence"]["checkpoint_bytes_match_original"], False)
        repeat["runs"][0]["seed"] = 43
        with self.assertRaisesRegex(ValueError, "training seed"):
            build_report(self.cartpole, self.diagnostics, ppo_reproducibility=repeat)

    def test_rejects_invalid_diagnostics_and_cross_benchmark_pairing(self):
        with self.assertRaisesRegex(ValueError, "schema version"):
            build_report(self.cartpole, self.diagnostics | {"schema_version": True})
        self.diagnostics["fields"]["square"]["execution_seconds"] = float("inf")
        with self.assertRaisesRegex(ValueError, "finite real"):
            build_report(self.cartpole, self.diagnostics)
        self.cartpole["runs"][0]["run"]["configuration"]["benchmark_id"] = "other-benchmark"
        with self.assertRaisesRegex(ValueError, "matching experiment and benchmark"):
            build_report(self.cartpole, self.diagnostics)

    def test_report_serializes_without_retaining_mutable_input_references(self):
        report = build_report(self.cartpole, self.diagnostics)
        self.diagnostics["fields"]["square"]["grid"]["points"] = 99
        self.assertEqual(report["scalar_diagnostics"]["fields"]["square"]["diagnostics"]["grid"]["points"], 3)
        wire = json.dumps(report, allow_nan=False)
        self.assertEqual(json.loads(wire), report)
