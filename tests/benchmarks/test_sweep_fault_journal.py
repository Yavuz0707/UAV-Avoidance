from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

from uav_avoidance.environment import FaultBudget, SimulationFault
from uav_avoidance.environment_session import GazeboEpisode
from uav_avoidance.environment_vec import IsolatedVecEnv
from uav_avoidance.errors import ReadTimeoutError


class SweepFaultJournalTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.root / "worker-faults.jsonl"

    def rows(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_threshold_keeps_the_original_fault_and_worker(self):
        # Exercise accounting without starting a new simulator or training run.
        vector = IsolatedVecEnv.__new__(IsolatedVecEnv)
        vector.config = SimpleNamespace(fault_log=self.log, split="train")
        vector.fault_budget = FaultBudget(.005)
        vector._workers = [SimpleNamespace(process=SimpleNamespace(pid=1234))]
        vector._last_fault = None
        for _ in range(49):
            vector.fault_budget.record(False)
        vector._count_fault(0, "vector_prefetch", "synthetic prepared-server timeout",
                            {"layout_id": "s1_static/train/100000"})
        self.assertFalse(vector.fault_budget.exceeded)
        self.assertEqual(vector.fault_budget.faults, 1)
        vector._check_fault_budget()
        vector.fault_budget.record(False)
        self.assertFalse(vector.fault_budget.exceeded)
        for _ in range(3):
            vector.fault_budget.record(True, episode=False)
        with self.assertRaisesRegex(SimulationFault, "4/50 episodes.*synthetic prepared-server timeout"):
            vector._check_fault_budget()
        first, abort = self.rows()
        self.assertEqual(first["worker_pid"], 1234)
        self.assertEqual(first["layout_id"], "s1_static/train/100000")
        self.assertEqual(abort["triggering_fault"]["origin"], "vector_prefetch")
        self.assertEqual(abort["triggering_fault"]["reason"], first["reason"])

    def test_gazebo_tail_and_original_exception_survive_temp_log_cleanup(self):
        episode = GazeboEpisode.__new__(GazeboEpisode)
        episode._fault_log = self.log
        episode._log_path = self.root / "gazebo.log"
        episode._log_path.write_bytes(b"x" * 5000 + b"synthetic stderr\n")
        episode.partition = "synthetic"
        episode._layout = SimpleNamespace(family="s1_static", split="train", seed=100000)
        episode.process = SimpleNamespace(poll=lambda: -11)
        episode.record_failure("step", ReadTimeoutError("synthetic missing tick"))
        episode._log_path.unlink()
        row, = self.rows()
        self.assertEqual(row["stage"], "gazebo_step")
        self.assertEqual(row["gazebo_exit_code"], -11)
        self.assertEqual(row["reason"], "ReadTimeoutError: synthetic missing tick")
        self.assertEqual(len(row["gazebo_log_tail"]), 4096)
        self.assertTrue(row["gazebo_log_tail"].endswith("synthetic stderr\n"))
