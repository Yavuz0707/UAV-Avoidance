from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from uav_avoidance.errors import DataUnavailableError, ReadTimeoutError
from uav_avoidance.functional_detectors import EpisodeTracker, Ledger, Tick, analytic_pairs, parse_tick
from uav_avoidance.functional_scenarios import Layout, Motion, Volume, canonical, catalog, feasible, generate, interval
from uav_avoidance.state import SimulationStatistics, SimulationTimestamp

Q = (0,0,0,1)
TEST_LAYOUT = Layout("probe","probe",0,(-1,0,.45),(3,0,.45))
CONTACT = (("x3::X3/base_link::collision","ground_plane::link::collision"),)


def tick(iteration, x, y=0, z=.45, pairs=()):
    return Tick(0,iteration,iteration*4_000_000,(x,y,z),Q,pairs=pairs)


def stats(iteration):
    return SimulationStatistics(SimulationTimestamp(iteration*4_000_000), iteration, paused=True)


class FunctionalGeometryTests(unittest.TestCase):
    def test_crossing_has_both_endpoints_outside(self):
        zone=Volume("zone","cylinder",(0,0,.45),(.1,.1,.25))
        layout=replace(TEST_LAYOUT,zones=(zone,))
        tracker=EpisodeTracker(layout,tick(0,-1))
        event=tracker.consume([tick(1,1)],wall_s=.035)
        self.assertEqual(event.kind,"restricted_zone")
        self.assertEqual(event.identifier,"zone")
        self.assertAlmostEqual(event.time_ns,1_060_000)
        self.assertAlmostEqual(event.depth_m,.47,places=5)
        self.assertFalse(tracker.outcome()["safe_success"])

    def test_vertical_nonintersection_and_boundary_crossing(self):
        zone=Volume("zone","box",(0,0,1.8),(.1,.1,.1))
        self.assertIsNone(interval(zone,(-1,0,.45),(1,0,.45),.37))
        tracker=EpisodeTracker(replace(TEST_LAYOUT,upper=(4,4,1)),tick(0,-1))
        event=tracker.consume([tick(1,-1,z=.83)],wall_s=.04)
        self.assertEqual(event.kind,"flight_boundary")
        self.assertEqual(event.identifier,"z_max")
        self.assertAlmostEqual(event.depth_m,.20)

    def test_native_contact_after_hover_and_at_same_tick_as_goal(self):
        layout=replace(TEST_LAYOUT,goal=(0,0,.45))
        tracker=EpisodeTracker(layout,tick(20,-1))
        event=tracker.consume([tick(21,.1,pairs=CONTACT)],wall_s=.03)
        self.assertEqual(event.kind,"physical_collision")
        self.assertEqual(event.identifier,"ground_plane")
        self.assertEqual(tracker.outcome()["time_to_terminal_ns"],4_000_000)

    def test_goal_and_timeout_are_explicit(self):
        goal=EpisodeTracker(replace(TEST_LAYOUT,goal=(0,0,.45)),tick(0,-1))
        goal.consume([tick(1,0)],wall_s=.035)
        self.assertTrue(goal.outcome()["safe_success"])
        self.assertAlmostEqual(goal.outcome()["path_length_m"],.70)
        timeout=EpisodeTracker(replace(TEST_LAYOUT,timeout_s=.004),tick(0,-1))
        event=timeout.consume([tick(1,-1)],wall_s=.035)
        self.assertEqual(event.kind,"timeout")
        self.assertEqual(timeout.outcome()["minimum_clearance_m"],None)
        self.assertAlmostEqual(timeout.outcome()["minimum_ground_clearance_m"],.08)
        self.assertEqual(timeout.outcome()["decision_timing"][0]["end_iteration"],1)

    def test_contact_wins_a_simultaneous_hazard(self):
        zone=Volume("zone","box",(.5,0,.45),(.13,1,.25))
        tracker=EpisodeTracker(replace(TEST_LAYOUT,zones=(zone,)),tick(0,-1))
        self.assertEqual(tracker.consume([tick(1,0,pairs=CONTACT)],wall_s=.04).kind,"physical_collision")

    def test_analytic_rotor_glance(self):
        box=Volume("box","box",(0,.64,.65),(.35,.35,.65))
        layout=replace(TEST_LAYOUT,solids=(box,))
        self.assertEqual(analytic_pairs(layout,tick(1,-.20)),("box",))
        self.assertEqual(analytic_pairs(layout,tick(2,-.20,y=-.1)),())

    def test_motion_is_bounded_by_simulation_time(self):
        motion=Motion(Volume("box","box",(0,0,.5),(.2,.2,.3)),(.5,0,0),1,2)
        self.assertEqual(motion.at(500_000_000).center,(0,0,.5))
        self.assertEqual(motion.at(2_000_000_000).center,(.5,0,.5))
        self.assertEqual(motion.at(8_000_000_000).center,(1,0,.5))


class LedgerTests(unittest.TestCase):
    def file(self, rows):
        directory=self.enterContext(tempfile.TemporaryDirectory())
        path=Path(directory)/"ticks.tsv"
        path.write_bytes(b"".join(rows))
        return path

    def row(self, iteration, providers=5, pairs=b""):
        return f"0\t{iteration}\t{iteration*4_000_000}\t-1,0,0.45,0,0,0,1\t-\t{providers}".encode()+pairs+b"\n"

    def test_latches_an_interior_only_event_with_clear_final_tick(self):
        only_contact=self.row(2,pairs=b"\tx3::rotor_0::collision\tbox::body::collision")
        reader=Ledger(self.file([self.row(1),only_contact,self.row(3)]))
        self.addCleanup(reader.close)
        ticks=reader.read(epoch=0,before=stats(0),end=stats(3))
        self.assertEqual(ticks[-1].pairs,())
        tracker=EpisodeTracker(TEST_LAYOUT,tick(0,-1))
        self.assertEqual(tracker.consume(ticks,wall_s=.04).time_ns,8_000_000)

    def test_truncated_and_skipped_ticks_fail_closed(self):
        lookup=Ledger(self.file([self.row(1)]))
        self.addCleanup(lookup.close)
        with self.assertRaisesRegex(ReadTimeoutError,"tick 2"):
            lookup.read(epoch=0,before=stats(0),end=stats(2),timeout=.01)
        skipped=Ledger(self.file([self.row(2)]))
        self.addCleanup(skipped.close)
        with self.assertRaisesRegex(DataUnavailableError,"Expected ledger"):
            skipped.read(epoch=0,before=stats(0),end=stats(1))

    def test_partial_tick_is_retried_without_skipping_bytes(self):
        row = self.row(2)
        path = self.file([self.row(1), row[:-2]])
        reader = Ledger(path)
        self.addCleanup(reader.close)

        def complete_row(_):
            with path.open("ab") as journal:
                journal.write(row[-2:])

        with patch("uav_avoidance.functional_detectors.time.sleep", side_effect=complete_row):
            ticks = reader.read(epoch=0, before=stats(0), end=stats(2))
        self.assertEqual([tick.iteration for tick in ticks], [1, 2])

    def test_missing_providers_are_never_clean(self):
        with self.assertRaisesRegex(DataUnavailableError,"providers"):
            parse_tick(self.row(1,providers=4))

    def test_unresolved_contact_pair_is_rejected(self):
        with self.assertRaisesRegex(DataUnavailableError,"unresolved"):
            parse_tick(self.row(1,pairs=b"\t\tbox::collision"))


class GeneratorTests(unittest.TestCase):
    def test_five_configurable_families_and_disjoint_seed_ranges(self):
        data=catalog()
        self.assertEqual(len(data["families"]),5)
        seeds=[set(range(low,high+1)) for low,high in data["seed_ranges"].values()]
        self.assertEqual(len(set.union(*seeds)),sum(map(len,seeds)))

    def test_test_split_requires_explicit_opt_in(self):
        with self.assertRaises(PermissionError):
            generate("oncoming","test",300000)
        with self.assertRaises(ValueError):
            generate("static","validation",300000)
        self.assertTrue(feasible(generate("oncoming","test",300000,allow_test=True)))

    def test_specs_are_deterministic_and_accepted_layouts_have_static_paths(self):
        for entry in catalog()["families"]:
            with self.subTest(family=entry["id"]):
                a=generate(entry["id"],"validation",200000)
                b=generate(entry["id"],"validation",200000)
                self.assertEqual(canonical(a),canonical(b))
                self.assertTrue(feasible(a))

    def test_solver_can_route_a_detour_and_reject_a_closed_barrier(self):
        open_barrier=Volume("wall","box",(1,0,.5),(.1,1,.5))
        blocked=replace(open_barrier,half=(.1,5,.5))
        self.assertTrue(feasible(replace(TEST_LAYOUT,solids=(open_barrier,))))
        self.assertFalse(feasible(replace(TEST_LAYOUT,solids=(blocked,))))
