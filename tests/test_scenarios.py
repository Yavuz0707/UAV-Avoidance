import json
from pathlib import Path
import tempfile
import unittest

from uav_avoidance.errors import InvalidRecordError
from uav_avoidance.scenarios import CATALOG, ROLE_KINDS, discover_worlds, load_scenarios

ROOT = Path(__file__).resolve().parents[1]


class ScenarioCatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root / "scenarios"
        self.directory.mkdir()

    def write_world(self, identifier):
        path = self.directory / f"{identifier}.sdf"
        path.write_text(f'<sdf version="1.10"><world name="{identifier}">'
                        '<scene><grid>true</grid></scene></world></sdf>', encoding="utf-8")
        return path

    def entry(self, identifier):
        return {
            "id": identifier,
            "category": "fixture",
            "world": f"{identifier}.sdf",
            "experiment_readiness": "visualization_only",
            "visualization": {"description": "Test scene", "grid": True},
            "entities": {role: [] for role in ROLE_KINDS},
        }

    def write_catalog(self, *entries):
        (self.root / CATALOG).write_text(
            json.dumps({"schema_version": 1, "scenarios": entries}), encoding="utf-8"
        )

    def test_real_catalog_matches_all_six_worlds(self):
        counts = {
            "civilian_static_obstacles": (3, 0, 0),
            "civilian_narrow_passage": (4, 0, 0),
            "civilian_moving_crossing": (2, 1, 0),
            "civilian_moving_parallel": (2, 1, 0),
            "civilian_restricted_zones": (2, 0, 2),
            "civilian_multiple_obstacles": (5, 1, 2),
        }
        scenarios = load_scenarios(ROOT)
        self.assertEqual(scenarios.keys(), counts.keys())
        for identifier, scenario in scenarios.items():
            with self.subTest(identifier=identifier):
                roles = dict(scenario.entities)
                self.assertEqual(scenario.world.stem, identifier)
                self.assertEqual(scenario.experiment_readiness, "visualization_only")
                self.assertEqual(roles["reference_markers"], ("start_marker", "destination_marker"))
                self.assertEqual(roles["passive_displays"], ("x3_display",))
                self.assertEqual(
                    tuple(len(roles[role]) for role in ("solid_obstacles", "animated_visuals", "restricted_zones")),
                    counts[identifier],
                )

    def test_discovers_unregistered_world_and_loads_new_entry(self):
        first = self.write_world("fixture_one")
        second = self.write_world("fixture_two")
        self.write_catalog(self.entry("fixture_one"))
        self.assertEqual(discover_worlds(self.root), (first, second))
        self.assertEqual(tuple(load_scenarios(self.root)), ("fixture_one",))
        self.write_catalog(self.entry("fixture_one"), self.entry("fixture_two"))
        self.assertEqual(load_scenarios(self.root)["fixture_two"].world, second)

    def test_missing_catalog_or_world_fails(self):
        with self.assertRaisesRegex(InvalidRecordError, "Local file unavailable.*catalog.json"):
            load_scenarios(self.root)
        self.write_catalog(self.entry("fixture"))
        with self.assertRaisesRegex(InvalidRecordError, "Local file unavailable.*fixture.sdf"):
            load_scenarios(self.root)

    def test_duplicate_identifiers_fail(self):
        self.write_catalog(self.entry("fixture"), self.entry("fixture"))
        with self.assertRaisesRegex(InvalidRecordError, "Duplicate scenario identifier: fixture"):
            load_scenarios(self.root)

    def test_invalid_metadata_fails_before_loading_world(self):
        self.write_world("fixture")
        for invalid_fields, message in (
            ({"category": "Spaces not allowed"}, "invalid category"),
            ({"experiment_readiness": "learning_ready"}, "invalid category or experiment readiness"),
            ({"visualization": {"description": "", "grid": True}}, "invalid visualization metadata"),
            ({"entities": {"solid_obstacles": []}}, "invalid entity inventory roles"),
        ):
            with self.subTest(fields=invalid_fields):
                self.write_catalog(self.entry("fixture") | invalid_fields)
                with self.assertRaisesRegex(InvalidRecordError, message):
                    load_scenarios(self.root)

    def test_inventory_must_match_world(self):
        self.write_world("fixture")
        entry = self.entry("fixture")
        entry["entities"]["animated_visuals"] = ["missing_crate"]
        self.write_catalog(entry)
        with self.assertRaisesRegex(InvalidRecordError, "missing from SDF.*missing_crate"):
            load_scenarios(self.root)

    def test_missing_local_asset_fails(self):
        file = self.write_world("fixture")
        world = file.read_text().replace(
            "</world>", "<include><uri>../assets/absent/model.sdf</uri></include></world>"
        )
        file.write_text(world, encoding="utf-8")
        self.write_catalog(self.entry("fixture"))
        with self.assertRaisesRegex(InvalidRecordError, "Local file unavailable.*absent/model.sdf"):
            load_scenarios(self.root)

    def test_escaping_and_remote_world_paths_fail(self):
        for reference, message in (
            ("../outside.sdf", "Path escapes its permitted directory"),
            ("https://example.invalid/world.sdf", "Expected a local relative reference"),
        ):
            with self.subTest(reference=reference):
                self.write_catalog(self.entry("fixture") | {"world": reference})
                with self.assertRaisesRegex(InvalidRecordError, message):
                    load_scenarios(self.root)
