from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from uav_avoidance.environment import FaultBudget
from uav_avoidance.environment_prefetch import PreparedServer
from uav_avoidance.errors import ReadTimeoutError

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from task13_9_checkpoint import read_rows, write_json
    from task13_10_protocol import configuration, round_plan
    from task13_10_schedule import schedule


class SweepRetryTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(TemporaryDirectory()))

    def test_budget_window_restarts_without_erasing_totals(self):
        budget = FaultBudget(.005)
        for _ in range(4):
            budget.record(True, episode=False)
        self.assertFalse(budget.exceeded)
        for _ in range(50):
            budget.record(False)
        self.assertTrue(budget.exceeded)
        budget.begin_attempt()
        self.assertFalse(budget.exceeded)
        self.assertEqual((budget.episodes, budget.faults), (50, 4))

    def test_discard_logs_that_the_speculative_failure_was_not_retried(self):
        from threading import Event
        attempted = Event()

        def fail(_):
            attempted.set()
            raise ReadTimeoutError("synthetic startup")
        log = self.output / "worker-faults.jsonl"
        pool = PreparedServer(fail, fault_log=log)
        pool.prepare(("s1_static", "validation", 200031), None)
        self.assertTrue(attempted.wait(2))
        pool.close()
        row, = read_rows(log)
        self.assertEqual(row["stage"], "startup_not_retried")
        self.assertFalse(row["scored"])
        self.assertEqual(row["layout_seed"], 200031)

    def test_scheduler_retries_once_then_continues_and_skips_final_states(self):
        plan = {"configs": ["C0", "C2", "C3"], "seeds": [2]}
        calls = []

        def run(config, seed, folder):
            calls.append(config)
            if config == "C2" or (config == "C0" and calls.count(config) == 1):
                return 1
            write_json(folder / "complete.json", {"seed": seed})
            return 0

        schedule(self.output, plan, run)
        self.assertEqual(calls, ["C0", "C0", "C2", "C2", "C3"])
        self.assertIn(" failed_twice C2 2 1", (self.output / "events.log").read_text())
        self.assertTrue((self.output / "C2/seed-2/failed_twice.json").is_file())
        schedule(self.output, plan, run)
        self.assertEqual(len(calls), 5)

    def test_round_two_admits_only_approved_configs_and_fresh_seeds(self):
        plan = round_plan(2)
        self.assertEqual(plan["configs"], ["C0", "C2", "C3", "C7"])
        self.assertEqual(plan["seeds"], [2, 3, 4])
        self.assertEqual(configuration("C7", 2)["z_action_scale"], .5)
        for name in ("C1", "C6", "C8"):
            with self.assertRaises(ValueError):
                configuration(name, 2)
