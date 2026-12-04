"""Test discovery, inventory, and lifecycle without Gazebo installed."""

import unittest
from unittest.mock import Mock, patch

from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from uav_avoidance.state_reader import StateReader

ADAPTER = "uav_avoidance.adapters.gazebo_transport"


class GazeboTransportReaderTest(unittest.TestCase):
    def setUp(self):
        factory = patch(f"{ADAPTER}._GazeboConnection")
        self.factory = factory.start()
        self.addCleanup(factory.stop)
        self.connection = self.factory.return_value
        self.connection.worlds.return_value = (True, ("demo",))
        self.connection.models.return_value = (True, ())

    def test_selects_single_world_by_default_and_lists_empty_scene(self):
        with GazeboTransportReader(timeout_s=1) as reader:
            self.assertEqual(reader.world_name, "demo")
            self.assertEqual(reader.list_models(timeout_s=1), ())
            endpoint, timeout_ms = self.connection.models.call_args.args
            self.assertEqual(endpoint, "/world/demo/scene/info")
            self.assertGreater(timeout_ms, 0)
            self.assertLessEqual(timeout_ms, 1000)

    def test_explicit_selection_survives_rediscovery_and_returns_model_records(self):
        self.connection.worlds.return_value = (True, ("empty", "demo"))
        self.connection.models.return_value = (True, ((4, "ground"), (6, "cube")))
        with GazeboTransportReader("demo", timeout_s=1) as reader:
            interface: StateReader = reader
            self.assertEqual(reader.discover_worlds(timeout_s=1), ("empty", "demo"))
            inventory = interface.list_models(timeout_s=1)
            self.assertEqual([(m.entity_id, m.name) for m in inventory], [(4, "ground"), (6, "cube")])
            self.assertEqual({m.world_name for m in inventory}, {"demo"})
            self.assertEqual(len({m.run_id for m in inventory}), 1)
            self.assertEqual(inventory, interface.list_models(timeout_s=1))
            self.assertEqual(reader.world_name, "demo")

    def test_multiple_worlds_require_explicit_selection(self):
        self.connection.worlds.return_value = (True, ("empty", "demo"))
        with self.assertRaisesRegex(DataUnavailableError, "Select world_name explicitly"):
            GazeboTransportReader(timeout_s=1)
        self.connection.close.assert_called_once()

    def test_unavailable_world_error_lists_choices(self):
        with self.assertRaisesRegex(DataUnavailableError, "missing.*demo"):
            GazeboTransportReader("missing", timeout_s=1)
        self.connection.close.assert_called_once()

    def test_successful_empty_discovery_is_distinct_from_transport_failure(self):
        self.connection.worlds.return_value = (True, ())
        with self.assertRaisesRegex(DataUnavailableError, "reported no worlds"):
            GazeboTransportReader(timeout_s=1)
        self.connection.close.assert_called_once()

    def test_early_discovery_failure_reports_unsuccessful_result(self):
        self.connection.worlds.return_value = (False, ())
        with self.assertRaisesRegex(DataUnavailableError, "/gazebo/worlds.*unsuccessful"):
            GazeboTransportReader(timeout_s=1)
        self.connection.close.assert_called_once()

    def test_deadline_expiry_during_discovery_is_a_timeout_and_releases_node(self):
        clock = Mock(return_value=0.0)

        def timed_out(_timeout_ms):
            clock.return_value = 1.0
            return False, ()

        self.connection.worlds.side_effect = timed_out
        with patch(f"{ADAPTER}.time.monotonic", clock):
            with self.assertRaisesRegex(ReadTimeoutError, "/gazebo/worlds"):
                GazeboTransportReader(timeout_s=1.0)
        self.connection.worlds.assert_called_once_with(1000)
        self.connection.close.assert_called_once()

    def test_response_after_deadline_is_rejected_even_when_successful(self):
        clock = Mock(return_value=0.0)
        with GazeboTransportReader(timeout_s=1) as reader:
            def late_reply(_endpoint, _timeout_ms):
                clock.return_value = 1.1
                return True, ()

            self.connection.models.side_effect = late_reply
            with patch(f"{ADAPTER}.time.monotonic", clock):
                with self.assertRaisesRegex(ReadTimeoutError, "/world/demo/scene/info"):
                    reader.list_models(timeout_s=1.0)

    def test_failed_scene_request_does_not_return_an_empty_inventory(self):
        self.connection.models.return_value = (False, ())
        with GazeboTransportReader(timeout_s=1) as reader:
            with self.assertRaisesRegex(DataUnavailableError, "scene/info.*unsuccessful"):
                reader.list_models(timeout_s=1)

    def test_bad_model_record_is_reported(self):
        self.connection.models.return_value = (True, ((8, ""),))
        with GazeboTransportReader(timeout_s=1) as reader:
            with self.assertRaises(InvalidRecordError):
                reader.list_models(timeout_s=1)

    def test_invalid_or_immediate_timeout_does_not_open_transport(self):
        for value in (-1.0, float("inf"), float("nan"), True):
            with self.subTest(timeout=value), self.assertRaises(ValueError):
                GazeboTransportReader(timeout_s=value)
        with self.assertRaises(ReadTimeoutError):
            GazeboTransportReader(timeout_s=0)
        self.factory.assert_not_called()

    def test_close_is_idempotent_and_prevents_further_requests(self):
        with GazeboTransportReader(timeout_s=1) as reader:
            reader.close()
            with self.assertRaisesRegex(DataUnavailableError, "closed"):
                reader.list_models(timeout_s=1)
        self.connection.close.assert_called_once()
        self.connection.models.assert_not_called()

    def test_context_manager_closes_on_an_exception(self):
        with self.assertRaisesRegex(ValueError, "body failed"):
            with GazeboTransportReader(timeout_s=1):
                raise ValueError("body failed")
        self.connection.close.assert_called_once()

    def test_pose_requires_a_model_from_the_latest_inventory(self):
        self.connection.models.side_effect = [(True, ((6, "cube"),)), (True, ())]
        with GazeboTransportReader(timeout_s=1) as reader:
            (model,) = reader.list_models(timeout_s=1)
            self.assertEqual(reader.list_models(timeout_s=1), ())
            with self.assertRaisesRegex(DataUnavailableError, "inventory"):
                reader.read_pose(model, timeout_s=1)
        self.connection.poses.assert_not_called()
