from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock

from uav_avoidance.environment_worker import dispatch

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = runpy.run_path(str(ROOT / "task13_10_protocol.py"))
EpisodeTrace = runpy.run_path(str(ROOT / "task13_10_diagnostics.py"))["EpisodeTrace"]


class SweepProtocolTests(unittest.TestCase):
    def test_candidates_are_one_factor_and_deferred_candidates_are_rejected(self):
        config = PROTOCOL["configuration"]
        baseline = config("C0")
        keys = ["goal", "progress", "slew_delta", "action_change", "ent_coef"]
        for index, key in enumerate(keys, 1):
            changed = config(f"C{index}")
            values = {**changed, **changed["reward"]}
            others = {**baseline, **baseline["reward"]}
            self.assertEqual({name for name, value in values.items()
                              if value != others[name]} - {"id", "reward"}, {key})
        for candidate in ("C6", "C7", "C8"):
            with self.assertRaises(ValueError):
                config(candidate)

    def test_current_runner_cannot_open_confirmation_or_test_scope(self):
        seeds = PROTOCOL["validation_seeds"]
        self.assertEqual(seeds("diagnostics"), tuple(range(200000, 200020)))
        self.assertEqual(seeds("tuning"), tuple(range(200000, 200050)))
        for scope in ("confirmation", "test", "train"):
            with self.assertRaises(ValueError):
                seeds(scope)

    def test_worker_keeps_autoreset_and_prepared_layout_pinned(self):
        model = Mock()
        model.last_metrics = {}
        model.reset.return_value = ("new_obs", {})
        model.step.return_value = ("old_obs", 2.0, False, True, {})
        options = {"family": "s1_static", "layout_seed": 200000}
        dispatch(model, "reset", {"seed": 0, "options": options,
                                  "prepare_seed": 1, "prepare_options": options})
        model.prepare_next.assert_called_once_with(seed=1, options=options)
        dispatch(model, "step", (None, 2, 3, options))
        model.reset.assert_called_with(seed=2, options=options)
        model.prepare_next.assert_called_with(seed=3, options=options)

    def test_trace_counts_strict_saturation_and_preserves_reward_sign(self):
        initial = {"goal_distance_m": 2.0, "altitude_m": .45, "elapsed_sim_ns": 0}
        record = EpisodeTrace(200000, initial)
        info = {"layout_seed": 200000, "goal_diagnostics": initial | {"elapsed_sim_ns": 100},
                "proposed_action": (.95, -.951, 1), "applied_action": (.95, -.951, .25),
                "body_twist_m_s": (0, 0, .125), "reward_terms": {"time": -.01}}
        record.observe(info, .05)
        trial, saved = {}, []
        record.finish(trial, {"terminal": {"kind": "timeout"}}, saved.append)
        metrics = trial["diagnostics"]
        self.assertEqual(metrics["saturation_xyz"], [0, 1, 1])
        self.assertEqual(metrics["reward_sums"]["time"], -.01)
        self.assertEqual(metrics["absolute_reward_sums"]["time"], .01)
        self.assertEqual(saved[0]["trace"][-1]["body_z_m_s"], .125)
        with self.assertRaisesRegex(ValueError, "switched"):
            record.observe(info | {"layout_seed": 200050}, .05)
