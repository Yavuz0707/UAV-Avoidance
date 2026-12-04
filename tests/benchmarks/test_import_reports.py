"""Exercise the saved-report importer with deterministic local fixtures."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rl_benchmarks.import_reports import compare_runs, import_run


class ImportReportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def write_run(self, name, seed=42, *, rewards=(8, 10), duration=2.5, checkpoint_bytes=None):
        directory = self.root / name
        directory.mkdir()
        contents = checkpoint_bytes if checkpoint_bytes is not None else name.encode()
        (directory / "model.zip").write_bytes(contents)
        checkpoint = {"file": "model.zip", "bytes": len(contents), "sha256": sha256(contents).hexdigest()}
        config = {
            "algorithm": "PPO", "environment": "CartPole-v1", "device": "cpu", "policy": "MlpPolicy",
            "requested_timesteps": 12, "max_episode_steps": 500, "runtime": {"python": "3.12.3"},
            "ppo": {"seed": seed, "n_steps": 8, "batch_size": 4, "n_epochs": 1},
        }
        training = {"actual_timesteps": 16, "training_seconds": duration,
                    "steps_per_second": 16 / duration if duration else None,
                    "completed_episodes": 3, "checkpoint": checkpoint}
        episode = lambda seed, reward: {
            "seed": seed, "episode_return": reward, "episode_length": reward, "terminated": True,
            "truncated": False, "termination_reason": "state_threshold",
        }
        evaluation = {
            "environment": "CartPole-v1", "device": "cpu", "seeds": [100, 101],
            "checkpoint": checkpoint, "loaded_timesteps": 16,
            "ppo": {"episodes": [episode(i, reward) for i, reward in zip((100, 101), rewards)]},
            "random": {"episodes": [episode(100, 2), episode(101, 4)]},
        }
        for filename, data in (("configuration.json", config), ("training-summary.json", training),
                               ("evaluation.json", evaluation)):
            (directory / filename).write_text(json.dumps(data), encoding="utf-8")
        return directory

    def change(self, directory, filename, **fields):
        path = directory / filename
        result = json.loads(path.read_text(encoding="utf-8")) | fields
        path.write_text(json.dumps(result), encoding="utf-8")

    def test_conversion_keeps_provenance_and_end_flags(self):
        directory = self.write_run("original")
        imported = import_run(directory, "example")
        run = imported.ppo
        self.assertEqual(run.configuration.seeds.training, (42,))
        self.assertEqual(run.configuration.seeds.test, (100, 101))
        self.assertEqual(run.execution_seconds, 2.5)
        self.assertEqual(run.reproducibility.to_dict()["actual_timesteps"], 16)
        self.assertIs(run.reproducibility.to_dict()["checkpoint_verified"], True)
        self.assertEqual([row.score for row in run.evaluations], [8, 10])
        self.assertIsNone(run.evaluations[0].success)
        raw = imported.episode_records.to_dict()["ppo"][0]
        self.assertEqual(raw["episode_length"], 8)
        self.assertIs(raw["terminated"], True)
        self.assertIs(raw["truncated"], False)

    def test_missing_measurements_remain_unavailable(self):
        directory = self.write_run("missing", duration=None)
        (directory / "model.zip").unlink()
        imported = import_run(directory, "missing")
        self.assertEqual(imported.ppo.status, "incomplete")
        self.assertIsNone(imported.ppo.execution_seconds)
        self.assertIsNone(imported.ppo.reproducibility.to_dict()["checkpoint_verified"])
        self.assertEqual(len(imported.ppo.evaluations), 2)

    def test_absent_failed_run_still_has_declared_seeds(self):
        imported = import_run(self.root / "failed", "failed", expected_seed=43,
                              expected_test=(100, 101), training_exit=1, evaluation_exit=None)
        self.assertEqual(imported.ppo.status, "failed")
        self.assertEqual(imported.ppo.configuration.seeds.test, (100, 101))
        self.assertEqual(imported.ppo.evaluations, ())
        self.assertIsNone(imported.ppo.reproducibility.to_dict()["actual_timesteps"])

    def test_partial_episode_preserves_unavailable_fields(self):
        directory = self.write_run("partial")
        self.change(directory, "evaluation.json", ppo={"episodes": [
            {"seed": 100, "status": "failed", "episode_return": 0, "success": False},
            {"seed": 101, "status": "incomplete"},
        ]})
        imported = import_run(directory, "partial", evaluation_exit=1)
        self.assertEqual(imported.ppo.status, "failed")
        self.assertEqual([row.status for row in imported.ppo.evaluations], ["failed", "incomplete"])
        self.assertEqual([row.score for row in imported.ppo.evaluations], [0.0, None])
        self.assertIs(imported.ppo.evaluations[0].success, False)

    def test_failed_training_retains_partial_timestep_count(self):
        directory = self.write_run("partial-training")
        self.change(directory, "training-summary.json", actual_timesteps=2)
        (directory / "evaluation.json").unlink()
        with self.assertRaisesRegex(ValueError, "below the requested"):
            import_run(directory, "partial-training")
        imported = import_run(directory, "partial-training", expected_test=(100, 101),
                              training_exit=124, evaluation_exit=None)
        self.assertEqual(imported.ppo.status, "failed")
        self.assertEqual(imported.ppo.reproducibility.to_dict()["actual_timesteps"], 2)
        self.assertIsNone(imported.ppo.reproducibility.to_dict()["loaded_timesteps"])

    def test_invalid_configuration_seed_and_evaluation_manifest(self):
        directory = self.write_run("configuration")
        with self.assertRaisesRegex(ValueError, "training seed"):
            import_run(directory, "configuration", expected_seed=43)
        with self.assertRaisesRegex(ValueError, "evaluation seed set"):
            import_run(directory, "configuration", expected_test=(100, 102))
        self.change(directory, "configuration.json", requested_timesteps=0)
        with self.assertRaisesRegex(ValueError, "requested_timesteps"):
            import_run(directory, "configuration")

    def test_rejects_malformed_inconsistent_or_modified_checkpoint(self):
        directory = self.write_run("mismatch")
        saved = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))["checkpoint"]
        self.change(directory, "evaluation.json", checkpoint=saved | {"sha256": "bad"})
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            import_run(directory, "mismatch")
        self.change(directory, "evaluation.json", checkpoint=saved | {"bytes": 99})
        with self.assertRaisesRegex(ValueError, "disagree"):
            import_run(directory, "mismatch")
        self.change(directory, "evaluation.json", checkpoint=saved, loaded_timesteps=15)
        with self.assertRaisesRegex(ValueError, "timestep count"):
            import_run(directory, "mismatch")
        self.change(directory, "evaluation.json", loaded_timesteps=16)
        (directory / "model.zip").write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "checkpoint bytes"):
            import_run(directory, "mismatch")

    def test_aggregate_uses_independent_runs_and_one_random_baseline(self):
        original = import_run(self.write_run("original", rewards=(8, 10)), "original")
        repeat = import_run(self.write_run("repeat", rewards=(20, 20)), "repeat")
        independent = import_run(self.write_run("independent", 43, rewards=(3, 7), duration=4.5), "independent")
        same_model = import_run(self.root / "original", "same-model")
        report = compare_runs(original, [repeat, independent, same_model])
        self.assertEqual([row["role"] for row in report["runs"]],
                         ["independent", "same_seed_repeat", "independent", "checkpoint_reuse"])
        aggregate = report["independent_training"]
        self.assertEqual(aggregate["run_count"], 2)
        self.assertEqual(aggregate["evaluation_run_means"]["mean"], 7.0)
        self.assertEqual(aggregate["evaluation_run_means"]["population_stddev"], 2.0)
        self.assertEqual(aggregate["paired_difference_run_means"]["mean"], 4.0)
        self.assertEqual(aggregate["cost"]["training_seconds"]["mean"], 3.5)
        self.assertEqual(report["random_baseline"]["summary"]["scores"]["count"], 2)
        self.assertTrue(report["runs"][2]["saved_random_matches_baseline"])

    def test_failed_independent_run_remains_in_denominator_metadata(self):
        original = import_run(self.write_run("original"), "original")
        failed = import_run(self.root / "failed", "failed", expected_seed=44,
                            expected_test=(100, 101), training_exit=124, evaluation_exit=None)
        report = compare_runs(original, [failed])
        self.assertEqual(report["independent_training"]["run_count"], 2)
        self.assertEqual(report["independent_training"]["cost"]["training_seconds"]["count"], 1)
        self.assertEqual(report["runs"][1]["summary"]["missing_count"], 2)
        self.assertIsNone(report["runs"][1]["paired_against_original_random"]["differences"])

    def test_comparison_rejects_changed_training_settings(self):
        original = import_run(self.write_run("original"), "original")
        changed = self.write_run("changed", 43)
        self.change(changed, "configuration.json", max_episode_steps=499)
        with self.assertRaisesRegex(ValueError, "training configuration differs"):
            compare_runs(original, [import_run(changed, "changed")])
