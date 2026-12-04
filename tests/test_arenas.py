import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from uav_avoidance.analysis.export import read_ndjson
from uav_avoidance.arenas import ArenaSessionError, open_arena, select_arena
from uav_avoidance.errors import InvalidRecordError, ReadTimeoutError
from uav_avoidance.state import CartesianPosition, CoordinateFrame, ModelIdentity, PoseSample
from uav_avoidance.state import SimulationStatistics, SimulationTimestamp

ROOT = Path(__file__).resolve().parents[1]
MODULE = "uav_avoidance.arenas"


class ArenaSelectionTests(unittest.TestCase):
    def test_catalog_selects_each_arena_and_reserves_holdout(self):
        for identifier, obstacles in (("arena_empty", 0), ("arena_single", 1),
                                      ("arena_multiple", 5), ("arena_inspection_holdout", 3)):
            with self.subTest(identifier=identifier):
                arena = select_arena(ROOT, identifier)
                self.assertEqual(arena.world.stem, identifier)
                self.assertEqual(arena.step_ns, 1_000_000)
                self.assertEqual(len(arena.obstacle_instances), obstacles)
                self.assertEqual(arena.inspection_only, identifier == "arena_inspection_holdout")

    def test_unknown_and_path_like_identifiers_are_rejected(self):
        for identifier in ("missing", "../arena_empty", None):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(InvalidRecordError, "Unknown arena"):
                select_arena(ROOT, identifier)

    def copy_inputs(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        for directory in ("scenarios/arenas", "assets/environment"):
            shutil.copytree(ROOT / directory, root / directory)
        return root

    def test_missing_local_asset_fails_before_start(self):
        root = self.copy_inputs()
        (root / "assets/environment/environment_box/model.sdf").unlink()
        with self.assertRaisesRegex(InvalidRecordError, "Local file unavailable.*environment_box"):
            select_arena(root, "arena_single")

    def test_duplicate_metadata_and_remote_asset_are_rejected(self):
        root = self.copy_inputs()
        catalog = root / "scenarios/arenas/catalog.json"
        original = catalog.read_text()
        data = json.loads(original)
        data["arenas"].append(data["arenas"][0])
        catalog.write_text(json.dumps(data))
        with self.assertRaisesRegex(InvalidRecordError, "duplicate"):
            select_arena(root, "arena_empty")
        catalog.write_text(original)
        world = root / "scenarios/arenas/arena_empty.sdf"
        world.write_text(world.read_text().replace("../../assets/environment/arena_ground/model.sdf",
                                                  "https://example.invalid/ground.sdf"))
        with self.assertRaisesRegex(InvalidRecordError, "relative local model"):
            select_arena(root, "arena_empty")


class ArenaLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.arena = select_arena(ROOT, "arena_empty")
        self.process = Mock(pid=1234)
        self.process.poll.return_value = None
        self.launch = self.start_patch("subprocess.Popen", return_value=self.process)
        self.kill = self.start_patch("os.killpg")
        self.transport = self.start_patch("GazeboTransportReader")
        self.reader = self.transport.return_value.__enter__.return_value
        clock = SimulationTimestamp(2_000_000)
        model = ModelIdentity("run", "arena_empty", 4, "arena_ground")
        self.reader.list_models.return_value = (model,)
        self.reader.read_clock.return_value = clock
        self.reader.read_statistics.return_value = SimulationStatistics(clock, iterations=2, paused=False,
                                                                       step_size_ns=1_000_000)
        self.reader.read_pose.return_value = PoseSample(
            model, clock, CoordinateFrame("arena_empty", "arena_ground"), CartesianPosition(0, 0, 0))

    def start_patch(self, name, **kwargs):
        patcher = patch(f"{MODULE}.{name}", **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_session_uses_private_partition_and_exports_snapshot(self):
        with open_arena(self.arena, timeout_s=2) as inspection:
            self.kill.assert_not_called()
            child_env = self.launch.call_args.kwargs["env"]
            options = self.transport.call_args.kwargs
            self.assertEqual(options["partition"], child_env["GZ_PARTITION"])
            self.assertNotEqual(options["partition"], os.environ.get("GZ_PARTITION"))
            self.assertLessEqual(options["timeout_s"], 2)
            self.assertEqual(inspection.clock.nanoseconds, 2_000_000)
            with tempfile.TemporaryDirectory() as temporary:
                directory = inspection.export(Path(temporary))
                records = read_ndjson(directory / "observations.ndjson")
                self.assertEqual([row.observation for row in records],
                                 [inspection.clock, inspection.statistics, *inspection.poses])
                self.assertEqual(json.loads((directory / "summary.json").read_text()), inspection.metadata())
        self.transport.return_value.__exit__.assert_called_once()
        self.kill.assert_called_once_with(1234, signal.SIGINT)
        self.process.wait.assert_called_once_with(timeout=3)

    def test_timeout_closes_server_even_when_reader_creation_fails(self):
        self.transport.side_effect = ReadTimeoutError("discovery timed out")
        with self.assertRaisesRegex(ArenaSessionError, "arena_empty.*discovery timed out"):
            with open_arena(self.arena):
                self.fail("Session unexpectedly opened")
        self.kill.assert_called_once_with(1234, signal.SIGINT)
        self.process.wait.assert_called_once_with(timeout=3)

    def test_caller_exception_still_cleans_up_and_escalates_if_needed(self):
        self.process.wait.side_effect = [subprocess.TimeoutExpired("gz", 3), 0]
        with self.assertRaisesRegex(RuntimeError, "caller failed"):
            with open_arena(self.arena):
                raise RuntimeError("caller failed")
        self.assertEqual([c.args for c in self.kill.call_args_list],
                         [(1234, signal.SIGINT), (1234, signal.SIGKILL)])
        self.assertEqual([c.kwargs["timeout"] for c in self.process.wait.call_args_list], [3, 2])
