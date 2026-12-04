"""Unit checks for the read-only topic adapters without native dependencies."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader, _GazeboConnection
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from uav_avoidance.state import CartesianPosition, CoordinateFrame, QuaternionOrientation


ADAPTER = "uav_avoidance.adapters.gazebo_transport"


def message(*, absent=(), **fields):
    return SimpleNamespace(HasField=lambda name: name in fields and name not in absent, **fields)


def timestamp(sec=0, nsec=0):
    return SimpleNamespace(sec=sec, nsec=nsec)


class GazeboObservationTest(unittest.TestCase):
    def setUp(self):
        factory = patch(f"{ADAPTER}._GazeboConnection")
        self.connection = factory.start().return_value
        self.addCleanup(factory.stop)
        self.connection.worlds.return_value = (True, ("civilian_demo",))
        self.connection.models.return_value = (True, ((8, "drop_cube"),))
        self.reader = GazeboTransportReader()
        self.addCleanup(self.reader.close)
        (self.cube,) = self.reader.list_models(timeout_s=1)

    def test_clock_reads_only_simulation_time_and_keeps_zero(self):
        self.connection.clock.return_value = message(sim=timestamp(), real=timestamp(9))
        self.assertEqual(self.reader.read_clock(timeout_s=1).nanoseconds, 0)
        self.connection.clock.return_value = message(sim=timestamp(2, 17))
        self.assertEqual(self.reader.read_clock(timeout_s=1).nanoseconds, 2_000_000_017)
        self.assertEqual(self.connection.clock.call_args.args[0], "/world/civilian_demo")

    def test_clock_missing_simulation_time_is_unavailable(self):
        self.connection.clock.return_value = message(real=timestamp(1))
        with self.assertRaisesRegex(DataUnavailableError, "no simulation time"):
            self.reader.read_clock(timeout_s=1)

    def test_clock_rejects_out_of_range_nanoseconds(self):
        for value in (-1, 1_000_000_000):
            with self.subTest(nsec=value), self.assertRaises(InvalidRecordError):
                self.connection.clock.return_value = message(sim=timestamp(1, value))
                self.reader.read_clock(timeout_s=1)

    def test_statistics_distinguish_absent_time_from_present_zero_time(self):
        self.connection.statistics.return_value = message(
            sim_time=timestamp(), step_size=timestamp(), real_time=timestamp(),
            absent=("real_time",), iterations=0, paused=False, real_time_factor=0.0,
        )
        stats = self.reader.read_statistics(timeout_s=1)
        self.assertEqual(stats.timestamp.nanoseconds, 0)
        self.assertEqual(stats.step_size_ns, 0)
        self.assertIsNone(stats.real_time_ns)
        self.assertEqual(stats.iterations, 0)
        self.assertIs(stats.paused, False)
        self.assertEqual(stats.real_time_factor, 0.0)

    def test_statistics_missing_simulation_time_is_unavailable(self):
        self.connection.statistics.return_value = message(iterations=0)
        with self.assertRaisesRegex(DataUnavailableError, "no simulation time"):
            self.reader.read_statistics(timeout_s=1)

    def test_pose_selects_model_id_and_uses_the_frame_timestamp(self):
        another = message(id=12, name="drop_cube", position=CartesianPosition(1, 1, 1))
        cube = message(id=8, name="drop_cube", position=CartesianPosition(0, 0, 0),
                       orientation=QuaternionOrientation(0, 0, 0, 1))
        self.connection.poses.return_value = message(
            pose=(another, cube), header=message(stamp=timestamp(0, 73)),
        )
        pose = self.reader.read_pose(self.cube, timeout_s=1)
        self.assertEqual(pose.timestamp.nanoseconds, 73)
        self.assertEqual(pose.frame, CoordinateFrame("civilian_demo", "drop_cube"))
        self.assertEqual(pose.position, CartesianPosition(0, 0, 0))
        self.assertEqual(pose.orientation, QuaternionOrientation(0, 0, 0, 1))

    def test_partial_pose_preserves_missing_orientation(self):
        cube = message(id=8, name="drop_cube", position=CartesianPosition(0, 0, 0))
        self.connection.poses.return_value = message(pose=(cube,), header=message(stamp=timestamp()))
        pose = self.reader.read_pose(self.cube, timeout_s=1)
        self.assertEqual(pose.position, CartesianPosition(0, 0, 0))
        self.assertIsNone(pose.orientation)

    def test_empty_pose_frame_is_distinct_from_a_timed_out_read(self):
        self.connection.poses.return_value = message(pose=(), header=message(stamp=timestamp()))
        with self.assertRaisesRegex(DataUnavailableError, "no observation"):
            self.reader.read_pose(self.cube, timeout_s=1)
        self.connection.poses.side_effect = ReadTimeoutError("no frame received")
        with self.assertRaises(ReadTimeoutError):
            self.reader.read_pose(self.cube, timeout_s=1)

    def test_pose_without_a_timestamp_is_unavailable(self):
        cube = message(id=8, name="drop_cube", position=CartesianPosition(0, 0, 0))
        self.connection.poses.return_value = message(pose=(cube,), header=message())
        with self.assertRaisesRegex(DataUnavailableError, "no simulation timestamp"):
            self.reader.read_pose(self.cube, timeout_s=1)


class GazeboSubscriptionTest(unittest.TestCase):
    def setUp(self):
        self.connection = _GazeboConnection.__new__(_GazeboConnection)
        self.node = Mock()
        self.connection._node = self.node
        self.connection._clock = object
        self.addCleanup(self.connection.close)

    def test_one_shot_clock_returns_first_observation_and_unsubscribes(self):
        first, second = object(), object()

        def subscribe(_kind, _topic, callback):
            callback(first)
            callback(second)
            return True

        self.node.subscribe.side_effect = subscribe
        self.assertIs(self.connection.clock("/world/demo", float("inf")), first)
        self.node.unsubscribe.assert_called_once_with("/world/demo/clock")

    def test_wait_timeout_unsubscribes(self):
        self.node.subscribe.return_value = True
        with patch(f"{ADAPTER}.time.monotonic", side_effect=[0.0, 1.0]):
            with self.assertRaises(ReadTimeoutError):
                self.connection.clock("/world/demo", 1.0)
        self.node.unsubscribe.assert_called_once_with("/world/demo/clock")

    def test_observation_after_deadline_is_rejected_and_unsubscribed(self):
        def subscribe(_kind, _topic, callback):
            callback(object())
            return True

        self.node.subscribe.side_effect = subscribe
        with patch(f"{ADAPTER}.time.monotonic", side_effect=[0.0, 2.0, 2.0]):
            with self.assertRaises(ReadTimeoutError):
                self.connection.clock("/world/demo", 1.0)
        self.node.unsubscribe.assert_called_once_with("/world/demo/clock")

    def test_rejected_subscription_reports_unavailable(self):
        self.node.subscribe.return_value = False
        with self.assertRaises(DataUnavailableError):
            self.connection.clock("/world/demo", float("inf"))
        self.node.unsubscribe.assert_not_called()

    def test_exhausted_deadline_does_not_subscribe(self):
        with patch(f"{ADAPTER}.time.monotonic", return_value=2.0):
            with self.assertRaises(ReadTimeoutError):
                self.connection.clock("/world/demo", 1.0)
        self.node.subscribe.assert_not_called()
