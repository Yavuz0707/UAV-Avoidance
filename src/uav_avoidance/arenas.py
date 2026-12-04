"""Catalog selection and scoped read-only inspection of static Gazebo arenas."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import signal
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree import ElementTree as ET

from .adapters.gazebo_transport import GazeboTransportReader
from .analysis.export import ExportRecord, write_ndjson
from .errors import DataUnavailableError, InvalidRecordError, ReadTimeoutError
from .state import ModelIdentity, PoseSample, SimulationStatistics, SimulationTimestamp

CATALOG = Path("scenarios/arenas/catalog.json")
GROUND = "arena_ground"
HOLDOUT = "arena_inspection_holdout"
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*\Z")


@dataclass(frozen=True, slots=True)
class Arena:
    identifier: str
    title: str
    purpose: str
    world: Path
    obstacle_instances: tuple[str, ...]
    step_ns: int
    source_hashes: tuple[tuple[str, str], ...]

    @property
    def inspection_only(self) -> bool:
        return self.identifier == HOLDOUT


class ArenaSessionError(RuntimeError):
    """The headless server could not be started, inspected, or reaped."""


def _read_local(path, directory):
    path = path.resolve()
    if not path.is_relative_to(directory.resolve()):
        raise InvalidRecordError(f"Path escapes its permitted directory: {path}")
    try:
        return path, path.read_bytes()
    except OSError as error:
        raise InvalidRecordError(f"Local file unavailable: {path}") from error


def _xml(data, path):
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        raise InvalidRecordError(f"Invalid SDF XML: {path}") from error


def _catalog_entries(data):
    try:
        metadata = json.loads(data)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise InvalidRecordError("Invalid arena catalog JSON") from error
    if (not isinstance(metadata, dict) or type(metadata.get("schema_version")) is not int
            or metadata["schema_version"] != 1 or not isinstance(metadata.get("arenas"), list)):
        raise InvalidRecordError("Expected a version 1 arena catalog")
    convention = {"world_axes": "right-handed, Z up", "position_unit": "m", "rotation_unit": "rad",
                  "ground_collision_z_m": 0, "visible_ground_size_m": [20, 20]}
    if metadata.get("coordinate_convention") != convention:
        raise InvalidRecordError("Unexpected arena coordinate convention")

    entries = {}
    for entry in metadata["arenas"]:
        if not isinstance(entry, dict):
            raise InvalidRecordError("Every arena entry must be an object")
        name, instances = entry.get("id"), entry.get("obstacle_instances")
        if (not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in entries
                or entry.get("world") != f"{name}.sdf"
                or any(not isinstance(entry.get(key), str) or not entry[key].strip()
                       for key in ("title", "purpose"))
                or not isinstance(instances, list)
                or any(not isinstance(item, str) or not IDENTIFIER.fullmatch(item) or item == GROUND
                       for item in instances)
                or len(set(instances)) != len(instances)):
            raise InvalidRecordError(f"Invalid or duplicate catalog entry: {name!r}")
        entries[name] = entry
    return entries


def select_arena(root: Path, identifier: str) -> Arena:
    """Resolve an exact catalog identifier and validate its static local includes."""
    root = root.resolve()
    catalog_path, catalog_data = _read_local(root / CATALOG, root)
    entries = _catalog_entries(catalog_data)
    if not isinstance(identifier, str) or identifier not in entries:
        raise InvalidRecordError(f"Unknown arena {identifier!r}. Available: {', '.join(sorted(entries))}")
    entry = entries[identifier]

    world_path, world_data = _read_local(catalog_path.parent / entry["world"], catalog_path.parent)
    worlds = _xml(world_data, world_path).findall("world")
    if len(worlds) != 1 or worlds[0].get("name") != identifier:
        raise InvalidRecordError(f"World name must match the catalog identifier: {identifier}")
    world = worlds[0]
    if world.find("model") is not None or world.find("actor") is not None:
        raise InvalidRecordError("Arena models must be local static includes")
    try:
        step = Decimal(world.findtext("physics/max_step_size", "")) * 1_000_000_000
        if not step.is_finite() or step <= 0 or step != step.to_integral_value():
            raise InvalidOperation
        step_ns = int(step)
    except InvalidOperation as error:
        raise InvalidRecordError(f"Expected a positive whole-nanosecond step in {identifier}") from error

    sources = {catalog_path: catalog_data, world_path: world_data}
    names = []
    asset_root = root / "assets/environment"
    for include in world.findall("include"):
        uri = (include.findtext("uri") or "").strip()
        parsed = urlsplit(uri)
        if (not uri or parsed.scheme or parsed.netloc or parsed.query or parsed.fragment
                or PurePosixPath(uri).is_absolute() or PurePosixPath(uri).suffix != ".sdf"):
            raise InvalidRecordError(f"Expected a relative local model SDF: {uri!r}")
        path, data = _read_local(world_path.parent / uri, asset_root)
        model_doc = _xml(data, path)
        models = model_doc.findall("model")
        if (len(models) != 1 or models[0].findtext("static") != "true"
                or model_doc.find(".//uri") is not None
                or include.findtext("static", "true") != "true"):
            raise InvalidRecordError(f"Expected a self-contained static model: {path}")
        names.append(include.findtext("name") or models[0].get("name"))
        sources[path] = data

    instances = tuple(entry["obstacle_instances"])
    if len(names) != len(instances) + 1 or set(names) != {GROUND, *instances}:
        raise InvalidRecordError(f"World model names do not match the catalog: {identifier}")
    hashes = tuple((path.relative_to(root).as_posix(), sha256(data).hexdigest())
                   for path, data in sorted(sources.items()))
    return Arena(identifier, entry["title"], entry["purpose"], world_path, instances, step_ns, hashes)


@dataclass(frozen=True, slots=True)
class ArenaInspection:
    arena: Arena
    models: tuple[ModelIdentity, ...]
    clock: SimulationTimestamp
    statistics: SimulationStatistics
    poses: tuple[PoseSample, ...]

    def metadata(self) -> dict:
        return {
            "schema_version": 1, "arena_id": self.arena.identifier, "title": self.arena.title,
            "purpose": self.arena.purpose, "inspection_only": self.arena.inspection_only,
            "world_name": self.models[0].world_name, "run_id": self.models[0].run_id,
            "simulation_time_ns": self.clock.nanoseconds, "timestep_ns": self.statistics.step_size_ns,
            "models": [asdict(model) for model in self.models],
            "source_sha256": dict(self.arena.source_hashes),
        }

    def export(self, results: Path) -> Path:
        """Write a snapshot and its provenance to a fresh directory."""
        output = Path(tempfile.mkdtemp(prefix=f"{self.arena.identifier}-", dir=results))
        model = self.models[0]
        write_ndjson(output / "observations.ndjson", (
            ExportRecord(model.run_id, model.world_name, record)
            for record in (self.clock, self.statistics, *self.poses)
        ))
        (output / "summary.json").write_text(json.dumps(self.metadata(), indent=2) + "\n", encoding="utf-8")
        return output


def _stop(process):
    for sig, timeout in ((signal.SIGINT, 3), (signal.SIGKILL, 2)):
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            continue
    raise ArenaSessionError(f"Could not reap Gazebo process {process.pid}")


@contextmanager
def open_arena(arena: Arena, *, timeout_s: float = 5.0):
    """Start an isolated server, yield an initialized snapshot, then reap the server."""
    if type(timeout_s) not in (int, float) or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError("Arena timeout must be finite and positive")
    partition = f"uav-arena-{uuid4().hex}"
    env = os.environ.copy()
    for display in ("DISPLAY", "WAYLAND_DISPLAY"):
        env.pop(display, None)
    env.update(GZ_PARTITION=partition, GZ_IP="127.0.0.1")
    deadline = time.monotonic() + timeout_s

    def remaining():
        budget = deadline - time.monotonic()
        if budget < 0.001:
            raise ReadTimeoutError("Arena initialization deadline exceeded")
        return budget

    with tempfile.TemporaryDirectory(prefix="uav-arena-") as scratch:
        log = Path(scratch) / "gazebo.log"
        try:
            with log.open("w", encoding="utf-8") as stream:
                process = subprocess.Popen(
                    ["gz", "sim", "-s", "-r", "-v", "3", str(arena.world)],
                    cwd=arena.world.parent, env=env, stdout=stream, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as error:
            raise ArenaSessionError(f"Could not start {arena.identifier}: {error}") from error
        try:
            try:
                with GazeboTransportReader(arena.identifier, timeout_s=remaining(), partition=partition) as reader:
                    models = tuple(sorted(reader.list_models(timeout_s=remaining()), key=lambda model: model.name))
                    expected = {GROUND, *arena.obstacle_instances}
                    if len(models) != len(expected) or {model.name for model in models} != expected:
                        raise DataUnavailableError("Live model inventory differs from the catalog")
                    clock = reader.read_clock(timeout_s=remaining())
                    stats = reader.read_statistics(timeout_s=remaining())
                    if stats.step_size_ns != arena.step_ns or stats.paused is not False or clock.nanoseconds == 0:
                        raise DataUnavailableError("Expected an advancing clock and the declared physics step")
                    poses = tuple(reader.read_pose(model, timeout_s=remaining()) for model in models)
                    remaining()
                if process.poll() is not None:
                    raise DataUnavailableError(f"Gazebo exited before initialization (status {process.returncode})")
            except (DataUnavailableError, InvalidRecordError, ReadTimeoutError) as error:
                diagnostics = log.read_text(errors="replace").strip()[-2000:]
                raise ArenaSessionError(f"{arena.identifier}: {error}\n{diagnostics}".rstrip()) from error
            yield ArenaInspection(arena, models, clock, stats, poses)
        finally:
            _stop(process)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arena_id", nargs="+", help="One or more arena catalog identifiers")
    parser.add_argument("--results", type=Path, help="Export into fresh subdirectories under this directory")
    parser.add_argument("--timeout", type=float, default=5.0, help="Initialization deadline in seconds")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    try:
        for identifier in args.arena_id:
            with open_arena(select_arena(root, identifier), timeout_s=args.timeout) as inspection:
                info = inspection.metadata()
            if args.results is not None:
                info["output_directory"] = str(inspection.export(args.results))
            print(json.dumps(info))
    except (ValueError, OSError, ArenaSessionError) as error:
        parser.exit(1, f"Arena inspection failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
