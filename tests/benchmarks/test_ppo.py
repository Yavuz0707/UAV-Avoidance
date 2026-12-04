"""Verify PPO configuration, checkpoint persistence, and paired evaluation."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from rl_benchmarks.evaluate_ppo import evaluate_saved_model
from rl_benchmarks.random_policy import evaluate_random_policy, run_episode
from rl_benchmarks.train_ppo import TrainingConfig, checkpoint_info, train


class PPOConfigurationTests(unittest.TestCase):
    def test_defaults_match_first_experiment(self):
        config = TrainingConfig()
        self.assertEqual((config.seed, config.timesteps), (42, 50_000))
        self.assertEqual((config.n_steps, config.batch_size, config.n_epochs), (2048, 64, 10))
        self.assertEqual(config.ppo_kwargs()["learning_rate"], 3e-4)

    def test_invalid_training_configurations(self):
        for kwargs in (
            {"timesteps": 0}, {"timesteps": True}, {"seed": -1}, {"seed": 2**32},
            {"n_steps": 1}, {"batch_size": 1}, {"batch_size": 100}, {"n_epochs": 0},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                TrainingConfig(**kwargs)

    def test_evaluation_rejects_actions_outside_cartpole_space(self):
        with self.assertRaisesRegex(ValueError, "outside its action space"):
            run_episode(10000, select_action=lambda _: 2)


class PPOCheckpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.run_dir = work / "training"
        with redirect_stdout(StringIO()):
            cls.summary = train(TrainingConfig(timesteps=9, n_steps=8, batch_size=4, n_epochs=1), cls.run_dir)

    def test_checkpoint_and_training_progress_are_persisted(self):
        checkpoint = self.run_dir / "model.zip"
        self.assertEqual(checkpoint_info(checkpoint), self.summary["checkpoint"])
        self.assertGreater(checkpoint.stat().st_size, 0)
        config = json.loads((self.run_dir / "configuration.json").read_text(encoding="utf-8"))
        self.assertEqual((config["environment"], config["device"]), ("CartPole-v1", "cpu"))
        self.assertEqual(config["requested_timesteps"], 9)
        self.assertEqual(self.summary["actual_timesteps"], 16)
        self.assertGreater(self.summary["training_seconds"], 0)
        progress = (self.run_dir / "training-progress.jsonl").read_text(encoding="utf-8")
        events = [json.loads(line) for line in progress.splitlines()]
        self.assertEqual([event["timestep"] for event in events if event["event"] == "rollout"], [8, 16])

    def test_reload_compares_both_policies_on_the_same_seeds(self):
        seeds = (10000, 10001)
        report = evaluate_saved_model(self.run_dir, seeds)
        self.assertEqual(report, evaluate_saved_model(self.run_dir, seeds))
        self.assertEqual(report["loaded_timesteps"], 16)
        for name in ("ppo", "random"):
            episodes = report[name]["episodes"]
            self.assertEqual([episode["seed"] for episode in episodes], list(seeds))
            self.assertEqual(report[name]["return_statistics"]["episode_count"], len(seeds))
            for episode in episodes:
                self.assertEqual(episode["episode_return"], episode["episode_length"])
                self.assertTrue(episode["terminated"] or episode["truncated"])
        expected, _ = evaluate_random_policy(seeds)
        self.assertEqual(
            [episode["episode_return"] for episode in report["random"]["episodes"]],
            [episode.episode_return for episode in expected],
        )

    def test_invalid_held_out_seed_sets(self):
        for seeds in ((), (10000, 10000), (42,), (-1,), (True,)):
            with self.subTest(seeds=seeds), self.assertRaises(ValueError):
                evaluate_saved_model(self.run_dir, seeds)

    def test_modified_checkpoint_is_rejected_before_loading(self):
        with TemporaryDirectory() as directory:
            damaged = Path(directory) / "damaged"
            copytree(self.run_dir, damaged)
            with (damaged / "model.zip").open("ab") as stream:
                stream.write(b"unexpected bytes")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                evaluate_saved_model(damaged, (10000,))


if __name__ == "__main__":
    unittest.main()
