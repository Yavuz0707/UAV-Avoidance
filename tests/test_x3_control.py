from types import SimpleNamespace
import unittest
from unittest.mock import patch

from uav_avoidance.adapters.x3_control import STEP_NS, X3Control, _Stream
from uav_avoidance.errors import DataUnavailableError, ReadTimeoutError
from uav_avoidance.state import ModelIdentity


class Message(SimpleNamespace):
    def HasField(self, field):
        return getattr(self, field, None) is not None


def stamp(iteration):
    seconds, nanos = divmod(iteration * STEP_NS, 1_000_000_000)
    return Message(sec=seconds, nsec=nanos)


def statistics(iteration, *, paused=True, size=STEP_NS):
    return Message(sim_time=stamp(iteration), iterations=iteration, paused=paused,
                   step_size=Message(sec=0, nsec=size), real_time_factor=1)


def pose(iteration, x=0):
    return Message(header=Message(stamp=stamp(iteration)),
                   pose=[Message(id=8, name="x3", position=Message(x=x, y=0, z=0),
                                 orientation=Message(x=0, y=0, z=0, w=1))])


class X3ControlTests(unittest.TestCase):
    def setUp(self):
        constructor = patch("uav_avoidance.adapters.x3_control._GazeboControlTransport")
        self.transport = self.enterContext(constructor).return_value
        self.transport.stats = _Stream()
        self.transport.poses = _Stream()
        self.transport.model = ModelIdentity("unit", "multicopter", 8, "x3")
        self.push_statistics(statistics(0, size=0))
        self.env = self.enterContext(X3Control("multicopter", partition="unit-test", timeout_s=0.02, settle_s=0))

    def push_statistics(self, message):
        self.transport.stats.receive(message)
        self.transport.control.side_effect = lambda *_args, **_kwargs: self.transport.stats.receive(message)

    def test_pause_accepts_zero_reported_step_at_start(self):
        boundary = self.env.pause()
        self.assertEqual((boundary.iterations, boundary.timestamp.nanoseconds), (0, 0))
        self.assertTrue(boundary.paused)

    def test_resume_requires_progress_and_pause_confirms_running_delta(self):
        self.env.pause()
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(statistics(2, paused=False))
        resumed = self.env.resume()
        self.assertEqual((resumed.iterations, resumed.paused), (2, False))
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(statistics(3))
        self.assertEqual(self.env.pause().iterations, 3)

    def test_control_step_verifies_25_and_50_ticks_and_estimates_velocity(self):
        self.env.pause()
        self.transport.poses.receive(pose(0))
        self.assertIsNone(self.env.read_pose().linear_velocity_world_mps)
        for count, total, x in ((25, 25, 0.125), (50, 75, 0.375)):
            with self.subTest(count=count):
                def advance(*_a, **_k):
                    self.transport.stats.receive(statistics(total))
                    self.transport.poses.receive(pose(total, x))

                self.transport.control.side_effect = advance
                result = self.env.control_step((0.5, 0, 0, 0), count)
                self.transport.publish.assert_called_with(0.5, 0, 0, 0)
                self.assertEqual(self.transport.control.call_args.kwargs,
                                 {"pause": True, "multi_step": count})
                self.assertEqual(result.after.timestamp.nanoseconds, total * STEP_NS)
                self.assertEqual(result.observation.pose.timestamp, result.after.timestamp)
                self.assertAlmostEqual(result.observation.linear_velocity_world_mps[0], 1.25)
                self.assertIsNone(self.env.read_pose().linear_velocity_world_mps)

    def test_stale_pose_times_out_and_exact_pose_can_be_retried(self):
        self.env.pause()
        self.transport.poses.receive(pose(0))
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(statistics(25))
        self.env.step(25)
        with self.assertRaisesRegex(ReadTimeoutError, "pose"):
            self.env.read_pose()
        self.transport.poses.receive(pose(25))
        self.assertEqual(self.env.read_pose().pose.timestamp.nanoseconds, 100_000_000)

    def test_paused_future_pose_is_rejected(self):
        self.env.pause()
        self.transport.poses.receive(pose(1))
        with self.assertRaisesRegex(DataUnavailableError, "future pose"):
            self.env.read_pose()

    def test_ack_alone_does_not_allow_unverified_step(self):
        self.env.pause()
        self.transport.control.side_effect = None
        with self.assertRaisesRegex(ReadTimeoutError, "statistics"):
            self.env.step(25)
        with self.assertRaisesRegex(DataUnavailableError, "verified world boundary"):
            self.env.read_pose()

    def test_iteration_overshoot_and_invalid_timestep_are_rejected(self):
        self.env.pause()
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(statistics(26))
        with self.assertRaisesRegex(DataUnavailableError, "got 26"):
            self.env.step(25)
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(statistics(27, size=1))
        with self.assertRaisesRegex(DataUnavailableError, "physics step"):
            self.env.pause()

    def test_inconsistent_iteration_timestamp_delta_is_rejected(self):
        self.env.pause()
        message = statistics(25)
        message.sim_time = stamp(24)
        self.transport.control.side_effect = lambda *_a, **_k: self.transport.stats.receive(message)
        with self.assertRaisesRegex(DataUnavailableError, "timing delta"):
            self.env.step(25)

    def test_rejected_service_does_not_claim_a_completed_step(self):
        self.env.pause()
        self.transport.control.side_effect = DataUnavailableError("rejected")
        with self.assertRaisesRegex(DataUnavailableError, "rejected"):
            self.env.step(25)
        with self.assertRaisesRegex(DataUnavailableError, "verified world boundary"):
            self.env.read_pose()

    def test_validation_precedes_publish_and_close_is_idempotent(self):
        self.env.pause()
        for count in (0, -1, True, 2**32):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.env.control_step((0.5, 0, 0, 0), count)
        with self.assertRaises(ValueError):
            self.env.send_twist(float("nan"), 0, 0, 0)
        self.transport.publish.assert_not_called()
        self.env.close()
        self.env.close()
        self.transport.close.assert_called_once()
        with self.assertRaisesRegex(DataUnavailableError, "closed"):
            self.env.pause()
