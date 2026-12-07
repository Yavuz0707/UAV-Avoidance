"""Load and validate the civilian visualization catalog without starting Gazebo."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from .catalog_files import IDENTIFIER, parse_xml, read_local
from .errors import InvalidRecordError

CATALOG = Path("scenarios/catalog.json")
Entity = tuple[ET.Element, bool]
Inventory = tuple[tuple[str, tuple[str, ...]], ...]

ROLE_KINDS = {
    "ground": "model",
    "solid_obstacles": "model",
    "animated_visuals": "actor",
    "restricted_zones": "model",
    "reference_markers": "model",
    "passive_displays": "model",
    "lights": "light",
}


@dataclass(frozen=True, slots=True)
class Scenario:
    identifier: str
    category: str
    world: Path
    experiment_readiness: str
    description: str
    grid: bool
    entities: Inventory


def _identifier(value: object) -> bool:
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _relative_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if not value or path.is_absolute() or any(char in value for char in ":\\?#"):
        raise InvalidRecordError(f"Expected a local relative reference: {value!r}")
    return path


def _asset(root: Path, source: Path, uri: str, *, model_uri: bool = False) -> tuple[Path, bytes]:
    assets = root / "assets"
    if model_uri and uri.startswith("model://"):
        relative = _relative_path(uri.removeprefix("model://"))
        for directory in (assets / "drones", assets / "environment", assets):
            candidate = directory / relative
            if candidate.is_file():
                return read_local(candidate, assets)
        raise InvalidRecordError(f"Local model resource unavailable: {uri}")
    return read_local(source.parent / _relative_path(uri), assets)


def _validate_visual_assets(root: Path, source: Path, element: ET.Element) -> None:
    references = [*element.findall(".//mesh/uri")]
    if element.tag == "actor":
        references.extend(element.findall("skin/filename"))
        references.extend(element.findall("animation/filename"))
        if element.find("skin/filename") is None:
            raise InvalidRecordError(f"Missing actor skin in {source.name}")
    for uri in {ref.text.strip() if ref.text else "" for ref in references}:
        path, data = _asset(root, source, uri, model_uri=True)
        if path.suffix.lower() == ".dae":
            document = parse_xml(data, path)
            for image in document.findall(".//{*}image/{*}init_from"):
                _asset(root, path, (image.text or "").strip())


def _world_entities(root: Path, path: Path, world: ET.Element) -> dict[str, Entity]:
    entities: dict[str, Entity] = {}

    def add(name: str | None, element: ET.Element, static: bool) -> None:
        if not name or name in entities:
            raise InvalidRecordError(f"Missing or duplicate SDF entity name in {path.name}: {name!r}")
        entities[name] = (element, static)

    for kind in ("model", "actor", "light"):
        for element in world.findall(kind):
            if element.find(".//include") is not None:
                raise InvalidRecordError(f"Nested models may not contain includes: {path.name}")
            _validate_visual_assets(root, path, element)
            add(element.get("name"), element, element.findtext("static") == "true")

    for include in world.findall("include"):
        asset, data = _asset(root, path, (include.findtext("uri") or "").strip())
        models = parse_xml(data, asset).findall("model")
        if asset.suffix != ".sdf" or len(models) != 1 or models[0].find(".//include") is not None:
            raise InvalidRecordError(f"Expected a local model SDF without nested includes: {asset}")
        model = models[0]
        _validate_visual_assets(root, asset, model)
        static = include.findtext("static", model.findtext("static")) == "true"
        add(include.findtext("name") or model.get("name"), model, static)
    return entities


def _inventory(entry: dict, identifier: str) -> Inventory:
    inventory = entry.get("entities")
    if not isinstance(inventory, dict) or inventory.keys() != ROLE_KINDS.keys():
        raise InvalidRecordError(f"{identifier}: invalid entity inventory roles")
    names = set()
    for role, items in inventory.items():
        if (not isinstance(items, list) or any(not _identifier(name) for name in items)
                or len(set(items)) != len(items) or names.intersection(items)):
            raise InvalidRecordError(f"{identifier}: invalid or duplicate names in {role}")
        names.update(items)
    return tuple((role, tuple(inventory[role])) for role in ROLE_KINDS)


def _validate_inventory(root: Path, path: Path, world: ET.Element, inventory: Inventory) -> None:
    actual = _world_entities(root, path, world)
    declared = {name for _, names in inventory for name in names}
    if declared != actual.keys():
        raise InvalidRecordError(
            f"{path.stem}: inventory differs from the SDF "
            f"(missing from catalog: {sorted(actual.keys() - declared)}, "
            f"missing from SDF: {sorted(declared - actual.keys())})"
        )
    for role, names in inventory:
        for name in names:
            element, static = actual[name]
            if element.tag != ROLE_KINDS[role] or (element.tag == "model" and not static):
                raise InvalidRecordError(f"{path.stem}: {name} has an incompatible SDF type for {role}")
            has_collision = element.find(".//collision") is not None
            if role == "solid_obstacles" and not has_collision:
                raise InvalidRecordError(f"{path.stem}: solid obstacle {name} requires collision geometry")
            if role in ("reference_markers", "restricted_zones", "animated_visuals") and has_collision:
                raise InvalidRecordError(f"{path.stem}: visual annotation {name} must have no collision geometry")


def _load_entry(root: Path, entry: dict) -> Scenario:
    identifier = entry["id"]
    category = entry.get("category")
    readiness = entry.get("experiment_readiness")
    visual = entry.get("visualization")
    if not _identifier(category) or readiness != "visualization_only":
        raise InvalidRecordError(f"{identifier}: invalid category or experiment readiness")
    if (not isinstance(visual, dict) or not isinstance(visual.get("description"), str)
            or not visual["description"].strip() or type(visual.get("grid")) is not bool):
        raise InvalidRecordError(f"{identifier}: invalid visualization metadata")
    reference = entry.get("world")
    if not isinstance(reference, str) or _relative_path(reference).suffix != ".sdf":
        raise InvalidRecordError(f"{identifier}: expected a relative .sdf world path")
    path, data = read_local(root / "scenarios" / reference, root / "scenarios")
    document = parse_xml(data, path)
    worlds = document.findall("world")
    if document.tag != "sdf" or len(worlds) != 1 or worlds[0].get("name") != identifier:
        raise InvalidRecordError(f"World name must match the catalog identifier: {identifier}")
    world = worlds[0]
    expected_grid = "true" if visual["grid"] else "false"
    if world.findtext("scene/grid") != expected_grid:
        raise InvalidRecordError(f"{identifier}: scene grid does not match visualization metadata")
    inventory = _inventory(entry, identifier)
    _validate_inventory(root, path, world, inventory)
    return Scenario(identifier, category, path, readiness, visual["description"], visual["grid"], inventory)


def load_scenarios(root: Path) -> dict[str, Scenario]:
    """Return validated scenarios keyed by ID, including any new catalog entries."""
    root = root.resolve()
    _, data = read_local(root / CATALOG, root / "scenarios")
    try:
        catalog = json.loads(data)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise InvalidRecordError("Invalid scenario catalog JSON") from error
    if (not isinstance(catalog, dict) or type(catalog.get("schema_version")) is not int
            or catalog["schema_version"] != 1 or not isinstance(catalog.get("scenarios"), list)
            or not catalog["scenarios"]):
        raise InvalidRecordError("Expected a nonempty version 1 scenario catalog")

    entries = {}
    for entry in catalog["scenarios"]:
        identifier = entry.get("id") if isinstance(entry, dict) else None
        if not _identifier(identifier):
            raise InvalidRecordError(f"Invalid scenario identifier: {identifier!r}")
        if identifier in entries:
            raise InvalidRecordError(f"Duplicate scenario identifier: {identifier}")
        entries[identifier] = entry
    return {identifier: _load_entry(root, entry) for identifier, entry in entries.items()}


def discover_worlds(root: Path) -> tuple[Path, ...]:
    """Find SDF world files under scenarios/, including unregistered candidates."""
    directory = root.resolve() / "scenarios"
    worlds = set()
    for candidate in sorted(directory.rglob("*.sdf")):
        path, data = read_local(candidate, directory)
        document = parse_xml(data, path)
        if document.tag == "sdf" and document.find("world") is not None:
            worlds.add(path)
    return tuple(sorted(worlds))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--discover", action="store_true", help="List other SDF worlds under scenarios/")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        scenarios = load_scenarios(root)
        if args.discover:
            registered = {entry.world for entry in scenarios.values()}
            for world in discover_worlds(root):
                if world not in registered:
                    print(f"UNCATALOGUED {world.relative_to(root)}")
        for entry in scenarios.values():
            print(f"PASS {entry.identifier} [{entry.category}] {entry.experiment_readiness}")
        print(f"Validated {len(scenarios)} scenarios")
    except InvalidRecordError as error:
        parser.exit(1, f"Scenario catalog validation failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
