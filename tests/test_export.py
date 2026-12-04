import csv
import json
import tempfile
import unittest
from pathlib import Path

from uav_avoidance.adapters.mock import MockStateReader
from uav_avoidance.analysis.export import (
    COLUMNS,
    ExportRecord,
    read_csv,
    read_ndjson,
    write_csv,
    write_ndjson,
)
from uav_avoidance.errors import InvalidRecordError
from uav_avoidance.state import (
    CartesianPosition,
    CoordinateFrame,
    ModelIdentity,
    PoseSample,
    QuaternionOrientation,
    SimulationStatistics,
    SimulationTimestamp,
)


FORMATS = (("csv", write_csv, read_csv), ("ndjson", write_ndjson, read_ndjson))


class ExportTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.directory = Path(directory)
        self.run_id = "mock-run"
        self.world = "demo"
        self.model = ModelIdentity(self.run_id, self.world, 0, 'cube, "témoin"')
        self.frame = CoordinateFrame("world", "cube\nbody")
        self.zero = SimulationTimestamp(0)
        self.large = SimulationTimestamp(2**53 + 1)
        position_only = PoseSample(
            self.model, self.large, self.frame, CartesianPosition(0.0, 0.0, 1.198136),
        )
        stats = SimulationStatistics(
            self.zero, iterations=0, paused=False, real_time_ns=self.large.nanoseconds,
            real_time_factor=0.0,
        )
        reader = MockStateReader({self.model: position_only}, statistics=stats)
        self.records = tuple(
            ExportRecord(self.run_id, self.world, observation)
            for observation in (
                self.zero,
                reader.read_pose(self.model, timeout_s=0),
                reader.read_statistics(timeout_s=0),
                SimulationStatistics(self.large, paused=True, step_size_ns=0),
                SimulationStatistics(self.large),
                PoseSample(
                    self.model, self.zero, self.frame,
                    orientation=QuaternionOrientation(0.0, 0.0, 0.0, 1.0),
                ),
            )
        )

    def test_round_trip_mixed_records_in_order(self):
        for extension, write, read in FORMATS:
            with self.subTest(format=extension):
                path = self.directory / f"records.{extension}"
                write(path, iter(self.records))
                actual = read(path)
                self.assertEqual(actual, self.records)
                self.assertIs(actual[2].observation.paused, False)
                self.assertIs(actual[3].observation.paused, True)
                self.assertIsNone(actual[4].observation.paused)
                self.assertIs(type(actual[1].observation.timestamp.nanoseconds), int)

    def test_csv_representation(self):
        path = self.directory / "records.csv"
        write_csv(path, self.records)
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(reader.fieldnames, list(COLUMNS))
            clock, pose, stats, _, unavailable, _ = reader
        self.assertEqual(clock["simulation_time_ns"], "0")
        self.assertEqual(pose["simulation_time_ns"], "9007199254740993")
        self.assertEqual(pose["entity_id"], "0")
        self.assertEqual(pose["position_x_m"], "0.0")
        self.assertEqual(pose["orientation_qw"], "")
        self.assertEqual(stats["iterations"], "0")
        self.assertEqual(stats["paused"], "false")
        self.assertEqual(unavailable["paused"], "")

    def test_ndjson_representation(self):
        path = self.directory / "records.ndjson"
        write_ndjson(path, self.records)
        clock, pose, stats, _, unavailable, _ = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(tuple(clock), COLUMNS)
        self.assertEqual(clock["schema_version"], 1)
        self.assertEqual(clock["simulation_time_ns"], 0)
        self.assertEqual(pose["simulation_time_ns"], 9007199254740993)
        self.assertIs(type(pose["simulation_time_ns"]), int)
        self.assertEqual(pose["position_x_m"], 0.0)
        self.assertIsNone(pose["orientation_qw"])
        self.assertIs(stats["paused"], False)
        self.assertIsNone(unavailable["paused"])

    def test_empty_dataset(self):
        for extension, write, read in FORMATS:
            with self.subTest(format=extension):
                path = self.directory / f"empty.{extension}"
                write(path, [])
                lines = path.read_text(encoding="utf-8").splitlines()
                self.assertEqual(lines, [",".join(COLUMNS)] if extension == "csv" else [])
                self.assertEqual(read(path), ())

    def test_invalid_envelope(self):
        with self.assertRaises(InvalidRecordError):
            ExportRecord("", self.world, self.zero)
        with self.assertRaises(InvalidRecordError):
            ExportRecord(self.run_id, "different-world", self.records[1].observation)
        with self.assertRaises(InvalidRecordError):
            ExportRecord(self.run_id, self.world, {"timestamp": 0})

    def test_invalid_ndjson_records(self):
        path = self.directory / "invalid.ndjson"
        write_ndjson(path, [self.records[1]])
        valid = json.loads(path.read_text(encoding="utf-8"))
        for fields in (
            {"schema_version": True},
            {"schema_version": 2},
            {"record_type": "unknown"},
            {"simulation_time_ns": 0.0},
            {"paused": False},
            {"position_x_m": None},
            {"position_x_m": float("nan")},
            {"unexpected": 0},
        ):
            with self.subTest(fields=fields):
                path.write_text(json.dumps(valid | fields) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(InvalidRecordError, "line 1"):
                    read_ndjson(path)
        path.write_text('{"schema_version": 1, "schema_version": 2}\n', encoding="utf-8")
        with self.assertRaisesRegex(InvalidRecordError, "Duplicate JSON field"):
            read_ndjson(path)

    def test_invalid_csv_records(self):
        path = self.directory / "invalid.csv"
        write_csv(path, [self.records[2]])
        with path.open(encoding="utf-8", newline="") as stream:
            row = next(csv.DictReader(stream))
        for field, value in (("paused", "0"), ("iterations", "-1"), ("simulation_time_ns", "0.0")):
            with self.subTest(field=field):
                with path.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=COLUMNS)
                    writer.writeheader()
                    writer.writerow(row | {field: value})
                with self.assertRaisesRegex(InvalidRecordError, "line 2"):
                    read_csv(path)
        path.write_text("run_id,world_name\n", encoding="utf-8")
        with self.assertRaisesRegex(InvalidRecordError, "Unexpected CSV header"):
            read_csv(path)

    def test_file_errors_and_cleanup(self):
        for extension, write, read in FORMATS:
            with self.subTest(format=extension):
                path = self.directory / "missing" / f"records.{extension}"
                with self.assertRaises(FileNotFoundError):
                    read(path)
                with self.assertRaises(FileNotFoundError):
                    write(path, self.records)
                with self.assertRaises(OSError):
                    write(self.directory, self.records)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_failed_export_preserves_destination(self):
        for extension, write, read in FORMATS:
            with self.subTest(format=extension):
                path = self.directory / f"records.{extension}"
                write(path, self.records)
                original = path.read_bytes()
                with self.assertRaises(InvalidRecordError):
                    write(path, [self.records[0], object()])
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(read(path), self.records)
                path.unlink()
        self.assertEqual(list(self.directory.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
