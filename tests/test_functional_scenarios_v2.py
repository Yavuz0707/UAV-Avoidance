from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import runpy
import unittest

from uav_avoidance.functional_detectors import EpisodeTracker, Tick
from uav_avoidance.functional_scenarios import BODY_RADIUS, ROOT, Volume
from uav_avoidance.functional_scenarios_v2 import (
    _certificate, _static_clear, _time_budget, canonical, catalog, descriptors, generate, materialize,
    threats, unavoidable_at_start,
)

SOURCE = Path(__file__).resolve().parents[1]
Q = (0.0, 0.0, 0.0, 1.0)


class FamilyTests(unittest.TestCase):
    def test_catalog_maps_thesis_families_and_preserves_old_manifest_digest(self):
        data = catalog()
        main = [v["id"] for v in data["families"] if v["main_comparison"]]
        self.assertEqual(main, ["s1_static", "s2_narrow_passage", "s3_encounter",
                                "s4_side_crossing", "s5_multiple_threat"])
        self.assertEqual(set(data["decisions"]), {"D1", "D2", "D3"})
        self.assertTrue(all(d["status"] == "advisor-unconfirmed" for d in data["decisions"].values()))
        previous = data["supersedes"]
        self.assertEqual(sha256((ROOT/previous["sealed_manifest"]).read_bytes()).hexdigest(),previous["sha256"])

    def test_splits_are_disjoint_and_robustness_is_disabled(self):
        data = catalog()
        pieces = [set(range(lo,hi+1)) for lo,hi in data["seed_ranges"].values()]
        self.assertEqual([len(s) for s in pieces],[500,100,100])
        self.assertEqual(len(set.union(*pieces)),700)
        with self.assertRaisesRegex(ValueError,"robustness is reserved"):
            generate("s1_static","validation",200000,profile="robustness")

    def test_sealed_layout_cannot_be_materialized_or_ranked_by_default(self):
        with self.assertRaises(PermissionError):
            generate("s1_static","test",300000)
        sealed = generate("s1_static","test",300000,allow_test=True)
        with self.assertRaises(PermissionError):
            materialize(sealed,plugin=Path("/plugin.so"),ledger=Path("/tmp/ticks.tsv"))
        with self.assertRaises(PermissionError):
            descriptors(sealed)

    def test_live_workloads_reject_even_explicitly_loaded_test_and_train_specs(self):
        runner = runpy.run_path(str(SOURCE/"tests/task13-7-verification.py"))
        for split,seed in [("train",100000),("test",300000)]:
            item = generate("s1_static",split,seed,allow_test=True)
            with self.assertRaises(PermissionError):
                runner["ValidationWitness"](item)
            with self.assertRaises(PermissionError):
                with runner["open_validation"](item):
                    self.fail("Server started an excluded layout")

    def test_specs_reproduce_and_geometry_varies_across_splits(self):
        a = generate("s3_encounter","train",100000)
        self.assertEqual(canonical(a),canonical(generate("s3_encounter","train",100000)))
        b = generate("s3_encounter","validation",200000)
        self.assertNotEqual(a.layout.start,b.layout.start)

    def test_threat_cap_and_composition_across_splits(self):
        data = catalog()
        for family in data["families"]:
            for split,(low,_) in data["seed_ranges"].items():
                for seed in range(low,low+10):
                    s = generate(family["id"],split,seed,allow_test=split=="test")
                    items = threats(s.layout,s.layout.start,0)
                    self.assertLessEqual(len(items),3)
                    if family["id"] == "s5_multiple_threat":
                        self.assertCountEqual([obj.category for obj in items],["solid","moving_solid","restricted_zone"])
                    if family["id"].startswith(("s1","s2","s3","s4")):
                        self.assertFalse(s.layout.zones)

    def test_zone_records_share_geometry_and_encode_zero_motion(self):
        scene = generate("s5_multiple_threat","validation",200000).layout
        motion = scene.motion
        stamp = round((motion.delay_s+0.2)*1e9)
        velocity = (0.2,0.3,0.0)
        items = {item.category:item for item in threats(scene,scene.start,stamp,observer_velocity_m_s=velocity)}
        zone = items["restricted_zone"]
        mover = items["moving_solid"]
        self.assertEqual(zone.relative_velocity_m_s,(0.0,0.0,0.0))
        self.assertEqual(mover.relative_velocity_m_s,tuple(x-y for x,y in zip(motion.velocity,velocity,strict=True)))
        self.assertEqual(zone.half_extent_m,scene.zones[0].half)
        self.assertEqual(zone.geometry_type,"cylinder")
        self.assertEqual(len(zone.relative_position_m),3)


class FeasibilityTests(unittest.TestCase):
    def test_narrow_path_can_detour_with_a_physical_gap_larger_than_proxy_and_margin(self):
        scene = generate("s2_narrow_passage","validation",200000)
        metric = descriptors(scene)
        rules = catalog()["shared"]
        diameter = 2*(BODY_RADIUS+rules["placement_margin_m"])
        self.assertTrue(metric["direct_static_intersection"])
        self.assertGreater(metric["passage_gap_m"],diameter)
        self.assertTrue(_static_clear(scene.layout,scene.route,diameter/2))
        self.assertGreater(len(scene.route),2)

    def test_time_to_conflict_and_lateral_budget_are_positive_for_encounter(self):
        scene = generate("s3_encounter","validation",200000)
        metric = descriptors(scene)
        required,available = _time_budget(scene.layout,catalog()["shared"],BODY_RADIUS+0.15)
        self.assertGreater(metric["time_to_conflict_s"],0.0)
        self.assertGreater(metric["closing_speed_m_s"],0.0)
        self.assertGreater(required,0.0)
        self.assertGreater(available,required)
        self.assertLess(scene.projected_duration_s,scene.layout.timeout_s)

    def test_zone_or_solid_already_at_start_is_labeled_and_rejected(self):
        s = generate("s1_static","validation",200000)
        obstacle = Volume("start_block","box",s.layout.start,(0.5,0.5,0.5))
        bad = replace(s.layout,solids=(obstacle,))
        shared = catalog()["shared"]
        self.assertTrue(unavoidable_at_start(bad,shared))
        self.assertEqual(_certificate(bad,shared),(None,"unavoidable_at_start"))

    def test_seeded_no_conflict_reports_unavailable_dynamic_metrics(self):
        s = generate("s3_encounter","validation",200009)
        self.assertIsNone(descriptors(s)["time_to_conflict_s"])
        self.assertIsNone(descriptors(s)["closing_speed_m_s"])


class SuccessMetricTests(unittest.TestCase):
    def test_s1_to_s4_flags_present_and_equal_for_goal_and_contact(self):
        for item in catalog()["families"][:4]:
            layout = generate(item["id"],"validation",200000).layout
            for contact,expected in (((),True),((("x3::body","wall::body"),),False)):
                with self.subTest(family=item["id"],goal=expected):
                    moving = (*layout.motion.volume.center,*Q) if layout.motion else None
                    hover = Tick(0,0,0,layout.goal,Q,moving=moving)
                    tracker = EpisodeTracker(layout,hover)
                    tracker.consume([Tick(0,1,4_000_000,layout.goal,Q,moving=moving,pairs=contact)],wall_s=0.05)
                    report = tracker.outcome()
                    self.assertIs(report["safe_success_thesis"],expected)
                    self.assertIs(report["safe_success_strict"],expected)
                    self.assertFalse(report["thesis_continuation_censored"])

    def test_first_zone_event_censors_thesis_continuation(self):
        layout = generate("x1_restricted_zone","validation",200000).layout
        zone = layout.zones[0]
        hover = Tick(0,0,0,layout.start,Q)
        tracker = EpisodeTracker(layout,hover)
        tracker.consume([Tick(0,1,4_000_000,zone.center,Q)],wall_s=0.05)
        report = tracker.outcome()
        self.assertEqual(report["outcome"],"restricted_zone")
        self.assertFalse(report["safe_success_strict"])
        self.assertFalse(report["safe_success_thesis"])
        self.assertTrue(report["thesis_continuation_censored"])


if __name__ == "__main__":
    unittest.main()
