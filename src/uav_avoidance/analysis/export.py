"""Versioned CSV and NDJSON for finite, passive simulation observations."""

import csv
import json
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from ..errors import InvalidRecordError
from ..state import (
    CartesianPosition,
    CoordinateFrame,
    ModelIdentity,
    PoseSample,
    QuaternionOrientation,
    SimulationStatistics,
    SimulationTimestamp,
)


type Observation = SimulationTimestamp | PoseSample | SimulationStatistics
type Cell = str | int | float | bool | None
type Row = dict[str, Cell]

SCHEMA_VERSION = 1
_IDENTITY = ("entity_id", "model_name", "reference_frame", "body_frame")
_POSITION = ("position_x_m", "position_y_m", "position_z_m")
_ORIENTATION = ("orientation_qx", "orientation_qy", "orientation_qz", "orientation_qw")
_STATS = ("iterations", "paused", "step_size_ns", "real_time_ns", "real_time_factor")
_POSE = (*_IDENTITY, *_POSITION, *_ORIENTATION)
COLUMNS = ("schema_version", "record_type", "run_id", "world_name", "simulation_time_ns", *_POSE, *_STATS)
_INTEGERS = ("schema_version", "simulation_time_ns", "entity_id", "iterations", "step_size_ns", "real_time_ns")
_NUMBERS = (*_POSITION, *_ORIENTATION, "real_time_factor")


@dataclass(frozen=True, slots=True)
class ExportRecord:
    """Associate an observation with its run and world, including clock and stats."""

    run_id: str
    world_name: str
    observation: Observation

    def __post_init__(self) -> None:
        for name, value in (("run_id", self.run_id), ("world_name", self.world_name)):
            if not isinstance(value, str) or not value.strip():
                raise InvalidRecordError(f"{name} must be a nonblank string")
        value = self.observation
        if not isinstance(value, (SimulationTimestamp, PoseSample, SimulationStatistics)):
            raise InvalidRecordError("Export requires a simulation timestamp, pose, or statistics record")
        if isinstance(value, PoseSample):
            if (value.model.run_id, value.model.world_name) != (self.run_id, self.world_name):
                raise InvalidRecordError("Pose identity must match the export run and world")


def _to_row(record: ExportRecord) -> Row:
    if not isinstance(record, ExportRecord):
        raise InvalidRecordError("Expected an ExportRecord")
    value = record.observation
    timestamp = value if isinstance(value, SimulationTimestamp) else value.timestamp
    row: Row = dict.fromkeys(COLUMNS)
    row.update(schema_version=SCHEMA_VERSION, run_id=record.run_id, world_name=record.world_name,
               simulation_time_ns=timestamp.nanoseconds)
    if isinstance(value, PoseSample):
        row.update(record_type="pose", entity_id=value.model.entity_id, model_name=value.model.name,
                   reference_frame=value.frame.reference, body_frame=value.frame.body)
        if value.position is not None:
            row.update(zip(_POSITION, (value.position.x, value.position.y, value.position.z), strict=True))
        if value.orientation is not None:
            q = value.orientation
            row.update(zip(_ORIENTATION, (q.x, q.y, q.z, q.w), strict=True))
    elif isinstance(value, SimulationStatistics):
        row.update(record_type="statistics")
        row.update((name, getattr(value, name)) for name in _STATS)
    else:
        row.update(record_type="clock")
    return row


def _group[Group](
    row: Row, names: tuple[str, ...], factory: Callable[..., Group],
) -> Group | None:
    values = [row[name] for name in names]
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise InvalidRecordError(f"Incomplete group starting at {names[0]}")
    return factory(*values)


def _from_row(row: Row) -> ExportRecord:
    if set(row) != set(COLUMNS):
        raise InvalidRecordError("Record does not match the export columns")
    version = row["schema_version"]
    if type(version) is not int or version != SCHEMA_VERSION:
        raise InvalidRecordError(f"Unsupported export schema version: {version!r}")

    kind = row["record_type"]
    run_id, world_name = row["run_id"], row["world_name"]
    timestamp = SimulationTimestamp(row["simulation_time_ns"])
    if kind == "pose":
        if any(row[name] is not None for name in _STATS):
            raise InvalidRecordError("Pose records cannot contain statistics")
        model = ModelIdentity(run_id, world_name, row["entity_id"], row["model_name"])
        frame = CoordinateFrame(row["reference_frame"], row["body_frame"])
        observation = PoseSample(
            model, timestamp, frame,
            position=_group(row, _POSITION, CartesianPosition),
            orientation=_group(row, _ORIENTATION, QuaternionOrientation),
        )
    elif kind == "statistics":
        if any(row[name] is not None for name in _POSE):
            raise InvalidRecordError("Statistics records cannot contain model pose fields")
        observation = SimulationStatistics(timestamp, **{name: row[name] for name in _STATS})
    elif kind == "clock":
        if any(row[name] is not None for name in (*_POSE, *_STATS)):
            raise InvalidRecordError("Clock records can only contain time and run/world identity")
        observation = timestamp
    else:
        raise InvalidRecordError(f"Unknown record type: {kind!r}")
    return ExportRecord(run_id, world_name, observation)


def _write_csv(stream: TextIO, records: Iterable[ExportRecord]) -> None:
    writer = csv.DictWriter(stream, fieldnames=COLUMNS)
    writer.writeheader()
    for record in records:
        row = _to_row(record)
        if type(row["paused"]) is bool:
            row["paused"] = "true" if row["paused"] else "false"
        writer.writerow(row)


def _write_ndjson(stream: TextIO, records: Iterable[ExportRecord]) -> None:
    for record in records:
        stream.write(json.dumps(_to_row(record), ensure_ascii=False, allow_nan=False) + "\n")


def _replace_export(
    path: str | Path, records: Iterable[ExportRecord],
    writer: Callable[[TextIO, Iterable[ExportRecord]], None],
) -> None:
    destination = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=destination.parent,
            prefix=".physics-export-", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            writer(stream, records)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_csv(path: str | Path, records: Iterable[ExportRecord]) -> None:
    """Write a UTF-8 CSV export with a header, replacing the file on success."""
    _replace_export(path, records, _write_csv)


def write_ndjson(path: str | Path, records: Iterable[ExportRecord]) -> None:
    """Write one UTF-8 JSON object per line, replacing the file on success."""
    _replace_export(path, records, _write_ndjson)


def _csv_number(value: str) -> int | float:
    try:
        return int(value)
    except ValueError:
        return float(value)


def _decode_csv(row: dict[str, str]) -> ExportRecord:
    if set(row) != set(COLUMNS) or any(value is None for value in row.values()):
        raise InvalidRecordError("CSV row has an unexpected number of fields")
    decoded: Row = {}
    for name, value in row.items():
        if value == "":
            decoded[name] = None
        elif name in _INTEGERS:
            decoded[name] = int(value)
        elif name in _NUMBERS:
            decoded[name] = _csv_number(value)
        elif name == "paused":
            if value not in ("true", "false"):
                raise InvalidRecordError("CSV paused field must be true, false, or blank")
            decoded[name] = value == "true"
        else:
            decoded[name] = value
    return _from_row(decoded)


def read_csv(path: str | Path) -> tuple[ExportRecord, ...]:
    """Read a physics export from CSV, validating its version and observations."""
    records = []
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        try:
            if reader.fieldnames != list(COLUMNS):
                raise InvalidRecordError("Unexpected CSV header")
            for row in reader:
                records.append(_decode_csv(row))
        except (ValueError, csv.Error) as error:
            raise InvalidRecordError(f"{path}, line {reader.line_num}: {error}") from error
    return tuple(records)


def _json_object(items: list[tuple[str, Cell]]) -> Row:
    row = dict(items)
    if len(row) != len(items):
        raise InvalidRecordError("Duplicate JSON field")
    return row


def read_ndjson(path: str | Path) -> tuple[ExportRecord, ...]:
    """Read a physics export from NDJSON, validating each observation."""
    records = []
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line, object_pairs_hook=_json_object)
                if not isinstance(row, dict):
                    raise InvalidRecordError("Expected a JSON object")
                records.append(_from_row(row))
            except ValueError as error:
                raise InvalidRecordError(f"{path}, line {number}: {error}") from error
    return tuple(records)
