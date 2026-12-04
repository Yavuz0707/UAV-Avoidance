"""Unit tests for the simulator-independent records and mock reader."""

import dataclasses
import math
import unittest

from uav_avoidance.adapters.mock import MockStateReader
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from uav_avoidance.state import (
    CartesianPosition,
    CoordinateFrame,
    ModelIdentity,
    PoseSample,
    QuaternionOrientation,
    SimulationStatistics,
    SimulationTimestamp,
)
from uav_avoidance.state_reader import StateReader


MODEL = ModelIdentity("run-a", "demo", 0, "sample")
TIME_ZERO = SimulationTimestamp(0)
FRAME = CoordinateFrame(reference="world", body="sample")
ORIGIN = CartesianPosition(0.0, 0.0, 0.0)
IDENTITY = QuaternionOrientation(0.0, 0.0, 0.0, 1.0)
POSE = PoseSample(MODEL, TIME_ZERO, FRAME, ORIGIN, IDENTITY)


class StateRecordsTest(unittest.TestCase):
    def test_time_and_entity_id_allow_zero(self):
        self.assertEqual(TIME_ZERO.nanoseconds, 0)
        self.assertEqual(MODEL.entity_id, 0)
        self.assertNotEqual(MODEL, dataclasses.replace(MODEL, run_id="run-b"))

    def test_timestamp_rejects_non_integral_negative_and_bool_values(self):
        for value in (-1, 1.2, True, "1"):
            with self.subTest(value=value), self.assertRaises(InvalidRecordError):
                SimulationTimestamp(value)

    def test_model_identity_rejects_blank_labels_and_invalid_entity_id(self):
        for change in (
            {"run_id": " "}, {"world_name": ""}, {"name": ""},
            {"entity_id": -1}, {"entity_id": False},
        ):
            with self.subTest(change=change), self.assertRaises(InvalidRecordError):
                dataclasses.replace(MODEL, **change)

    def test_position_accepts_signed_finite_coordinates(self):
        p = CartesianPosition(-2.0, 3, 0.0)
        self.assertEqual((p.x, p.y, p.z), (-2.0, 3, 0.0))

    def test_position_rejects_nonfinite_and_non_numeric_coordinates(self):
        for value in (math.nan, math.inf, -math.inf, False, "0"):
            with self.subTest(value=value), self.assertRaises(InvalidRecordError):
                CartesianPosition(value, 0, 0)

    def test_quaternion_accepts_identity_and_its_sign_equivalent(self):
        self.assertEqual(IDENTITY.w, 1.0)
        self.assertEqual(QuaternionOrientation(0, 0, 0, -1).w, -1)

    def test_quaternion_rejects_zero_norm_nonunit_and_nonfinite_values(self):
        for value in (0, 2, math.nan):
            with self.subTest(value=value), self.assertRaises(InvalidRecordError):
                QuaternionOrientation(0, 0, 0, value)

    def test_frame_rejects_empty_name(self):
        with self.assertRaises(InvalidRecordError):
            CoordinateFrame(reference="world", body=" ")

    def test_pose_distinguishes_partial_observation_from_zero_position(self):
        position_only = PoseSample(MODEL, TIME_ZERO, FRAME, position=ORIGIN)
        orientation_only = PoseSample(MODEL, TIME_ZERO, FRAME, orientation=IDENTITY)
        self.assertEqual(position_only.position, ORIGIN)
        self.assertIsNone(position_only.orientation)
        self.assertIsNone(orientation_only.position)
        self.assertEqual(orientation_only.orientation, IDENTITY)

    def test_pose_rejects_missing_observation_and_invalid_nested_values(self):
        for change in (
            {"position": None, "orientation": None},
            {"frame": None}, {"timestamp": 0}, {"position": (0, 0, 0)},
            {"model": "sample"}, {"orientation": (0, 0, 0, 1)},
        ):
            with self.subTest(change=change), self.assertRaises(InvalidRecordError):
                dataclasses.replace(POSE, **change)

    def test_statistics_distinguish_zero_and_false_from_unavailable(self):
        unavailable = SimulationStatistics(TIME_ZERO)
        measured = SimulationStatistics(
            TIME_ZERO, iterations=0, paused=False, step_size_ns=0,
            real_time_ns=0, real_time_factor=0.0,
        )
        for field, expected in (
            ("iterations", 0), ("paused", False), ("step_size_ns", 0),
            ("real_time_ns", 0), ("real_time_factor", 0.0),
        ):
            with self.subTest(field=field):
                self.assertIsNone(getattr(unavailable, field))
                self.assertEqual(getattr(measured, field), expected)
        self.assertIs(measured.paused, False)

    def test_statistics_reject_invalid_values(self):
        for change in (
            {"timestamp": 0}, {"iterations": -1}, {"step_size_ns": 1.5},
            {"real_time_ns": False}, {"paused": 0},
            {"real_time_factor": -1}, {"real_time_factor": math.inf},
        ):
            with self.subTest(change=change), self.assertRaises(InvalidRecordError):
                dataclasses.replace(SimulationStatistics(TIME_ZERO), **change)

    def test_records_are_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            POSE.position = None


class MockStateReaderTest(unittest.TestCase):
    def test_mock_returns_model_pose_and_statistics(self):
        stats = SimulationStatistics(TIME_ZERO, iterations=0)
        poses = {MODEL: POSE}
        reader: StateReader = MockStateReader(poses, statistics=stats)
        poses.clear()
        self.assertEqual(reader.list_models(timeout_s=0), (MODEL,))
        self.assertEqual(reader.read_pose(MODEL, timeout_s=0), POSE)
        self.assertEqual(reader.read_statistics(timeout_s=0), stats)

    def test_empty_inventory_is_successful(self):
        self.assertEqual(MockStateReader().list_models(timeout_s=0), ())

    def test_missing_data_raises_data_unavailable(self):
        reader = MockStateReader({MODEL: None})
        self.assertEqual(reader.list_models(timeout_s=0), (MODEL,))
        with self.assertRaises(DataUnavailableError):
            reader.read_pose(MODEL, timeout_s=0)
        with self.assertRaises(DataUnavailableError):
            reader.read_pose(dataclasses.replace(MODEL, entity_id=1), timeout_s=0)
        with self.assertRaises(DataUnavailableError):
            reader.read_statistics(timeout_s=0)

    def test_timeout_precedes_unavailable_data_without_sleeping(self):
        reader = MockStateReader(response_time_s=0.25)
        for read in (
            reader.list_models, reader.read_statistics,
            lambda *, timeout_s: reader.read_pose(MODEL, timeout_s=timeout_s),
        ):
            with self.subTest(read=read), self.assertRaises(ReadTimeoutError):
                read(timeout_s=0.24)
        self.assertEqual(reader.list_models(timeout_s=0.25), ())

    def test_invalid_timeout_is_rejected(self):
        reader = MockStateReader()
        for timeout in (-1, math.nan, math.inf, True):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                reader.list_models(timeout_s=timeout)

    def test_mock_rejects_mismatched_pose_and_mixed_inventories(self):
        other = dataclasses.replace(MODEL, run_id="run-b")
        with self.assertRaises(InvalidRecordError):
            MockStateReader({other: POSE})
        with self.assertRaises(InvalidRecordError):
            MockStateReader({MODEL: POSE, other: None})

    def test_mock_rejects_invalid_model_argument(self):
        with self.assertRaises(InvalidRecordError):
            MockStateReader().read_pose("sample", timeout_s=0)
