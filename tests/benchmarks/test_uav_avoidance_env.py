from dataclasses import replace
from pathlib import Path
import unittest
import math
import tempfile

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, FaultBudget, SimulationFault, UAVAvoidanceEnv
from uav_avoidance.environment_contract import (
    RewardWeights, applied_action, cpa, end_flags, nearest_surface, observation, reward_terms, world_to_body,
)
from uav_avoidance.environment_session import PausedJournal
from uav_avoidance.errors import DataUnavailableError
from uav_avoidance.state import SimulationStatistics, SimulationTimestamp
from uav_avoidance.functional_detectors import Tick
from uav_avoidance.functional_scenarios import Volume
from uav_avoidance.functional_scenarios_v2 import catalog,generate

Q=(0.,0.,0.,1.)
FAMILIES=tuple(item["id"] for item in catalog()["families"])


class ContractTests(unittest.TestCase):
    def test_cpa_matches_all_eight_thesis_table_2_examples(self):
        cases=[
            ((100,0,0),(-10,0,0),10,0),((50,5,0),(-10,0,0),5,5),
            ((10,0,0),(5,0,0),0,10),((3,4,0),(0,0,0),0,5),
            ((100,0,0),(-1,0,0),10,90),((0,30,0),(0,-6,0),5,0),
            ((10,30,0),(0,-6,0),5,10),((0,0,40),(0,0,-4),10,0),
        ]
        for p,v,want_t,want_d in cases:
            with self.subTest(p=p,v=v):
                t,d=cpa(p,v)
                self.assertAlmostEqual(t,want_t,places=9)
                self.assertAlmostEqual(d,want_d,places=9)

    def test_surface_projections_for_inside_and_outside(self):
        box=Volume("box","box",(0.,0.,0.),(2.,1.,3.))
        tube=Volume("tube","cylinder",(0.,0.,0.),(1.,1.,3.))
        self.assertEqual(nearest_surface(box,(3.,0.,0.)),((-1.,0.,0.),1.))
        self.assertEqual(nearest_surface(box,(0.,0.,0.)),((0.,1.,0.),-1.))
        self.assertEqual(nearest_surface(tube,(0.,0.,0.)),((1.,0.,0.),-1.))
        self.assertEqual(nearest_surface(tube,(0.,0.,4.)),((0.,0.,-1.),1.))

    def test_each_family_has_finite_sorted_slots_and_zero_padding(self):
        self.assertFalse(UAVAvoidanceEnv.metadata["threat_type_extension"])
        for name in FAMILIES:
            with self.subTest(family=name):
                layout=generate(name,"validation",200000).layout
                moving=(*layout.motion.at(0).center,*Q) if layout.motion else None
                pose=Tick(0,0,0,layout.start,Q,moving)
                vector,_,_=observation(layout,pose,(.1,0.,0.),horizon=10,eps=1e-12,margin=.15)
                self.assertEqual(vector.shape,(36,))
                self.assertEqual(vector.dtype,np.float32)
                self.assertTrue(np.isfinite(vector).all())
                slots=vector[9:].reshape((3,9))
                count=len(layout.solids)+len(layout.zones)+bool(layout.motion)
                self.assertLessEqual(count,3)
                self.assertTrue(np.all(slots[:count,-1]==1))
                self.assertTrue(np.all(slots[count:]==0))
                actual=[np.linalg.norm(row[:3]) for row in slots[:count]]
                self.assertEqual(actual,sorted(actual))
                self.assertTrue(np.allclose(slots[:count,3:6],[-.1,0.,0.]))

    def test_oversubscribed_threat_records_are_rejected(self):
        base=generate("s1_static","validation",200009).layout
        layout=replace(base,solids=base.solids*4)
        with self.assertRaisesRegex(ValueError,"at most three"):
            observation(layout,Tick(0,0,0,base.start,Q),(0.,0.,0.),horizon=10,eps=1e-12,margin=.15)

    def test_action_slew_scale_and_yaw_transform(self):
        candidate=np.array([1.,-1.,1.],dtype=np.float32)
        previous=np.zeros(3,dtype=np.float32)
        raw,actual,cmd=applied_action(candidate,previous,math.pi/2,.5,None)
        np.testing.assert_array_equal(raw,candidate)
        np.testing.assert_array_equal(actual,[.5,-.5,.5])
        np.testing.assert_allclose(cmd,[-.25,-.25,.25,0.])
        np.testing.assert_allclose(world_to_body((1,0,0),0),[.5,0.,0.,0.])

    def test_action_filter_receives_copy_and_cannot_return_invalid_vectors(self):
        prev=np.zeros(3,dtype=np.float32)
        with self.assertRaises(ValueError):
            applied_action(prev,prev,0.,.5,lambda _: (0.,np.nan,0.))
        proposed,applied,_=applied_action((.4,0.,0.),prev,0.,.5,lambda vector: -vector)
        self.assertGreater(proposed[0],0)
        self.assertLess(applied[0],0)

    def test_reward_components(self):
        weights=RewardWeights()
        terms=reward_terms(weights,3.,2.5,"physical_collision",.1,.15,np.ones(3),np.zeros(3))
        self.assertEqual(terms["progress"],.5)
        self.assertEqual(terms["collision"],-weights.collision)
        self.assertEqual(terms["safety_margin"],-weights.safety_margin)
        self.assertAlmostEqual(terms["action_change"],-weights.action_change*math.sqrt(3))
        self.assertEqual(terms["time"],-weights.time)
        self.assertEqual(terms["goal"],0.)

    def test_terminal_mapping_and_fault_budget(self):
        for name in ("goal","physical_collision","restricted_zone","flight_boundary"):
            self.assertEqual(end_flags(name),(True,False))
        self.assertEqual(end_flags("timeout"),(False,True))
        self.assertEqual(end_flags(None),(False,False))
        self.assertEqual(end_flags(None,fault=True),(False,True))
        budget=FaultBudget(.005)
        for _ in range(199):
            budget.record(False)
        budget.record(True)
        self.assertFalse(budget.exceeded)
        for _ in range(2):
            budget.record(True)
            self.assertFalse(budget.exceeded)
        budget.record(True)
        self.assertTrue(budget.exceeded)

    def test_test_split_remains_guarded_on_config_and_reset(self):
        with self.assertRaises(PermissionError):
            EnvironmentConfig(Path("/plugin.so"),split="test")
        with UAVAvoidanceEnv(EnvironmentConfig(Path("/plugin.so"))) as env:
            with self.assertRaises(PermissionError):
                env.reset(options={"split":"test"})


class PausedJournalTests(unittest.TestCase):
    def test_exact_paused_pose_has_no_timestamp_or_iteration_tolerance(self):
        with tempfile.TemporaryDirectory() as scratch:
            path=Path(scratch)/"paused.tsv"
            path.write_text("0\t25\t100000000\t1,0,0,0,0,0,1\t-\n")
            expected=SimulationStatistics(SimulationTimestamp(100_000_000),25,paused=True)
            reader=PausedJournal(path)
            try:
                self.assertEqual(reader.read(expected).position,(1.,0.,0.))
            finally:
                reader.close()
            reader=PausedJournal(path)
            try:
                with self.assertRaises(DataUnavailableError):
                    reader.read(SimulationStatistics(SimulationTimestamp(100_000_000),24,paused=True))
            finally:
                reader.close()


class FaultSession:
    def __init__(self,spec,*args,**kwargs):
        self.hover=Tick(0,0,0,spec.layout.start,Q)
        self.detector_hover=self.hover
        self.hover_velocity=(0.,0.,0.)
        self.partition="test-double"

    def step(self,twist):
        raise DataUnavailableError("synthetic missing journal tick")

    def close(self):
        pass


class EnvironmentTests(unittest.TestCase):
    def test_fault_truncates_without_outcome_or_reward_and_points_at_abort(self):
        config=EnvironmentConfig(Path("/plugin.so"),split="validation",families=("s1_static",))
        with UAVAvoidanceEnv(config,session_factory=FaultSession) as env:
            for _ in range(49):
                env.fault_budget.record(False)
            for _ in range(3):
                env.fault_budget.record(True, episode=False)
            initial,_=env.reset(seed=42)
            obs,reward,terminated,truncated,info=env.step(np.zeros(3,dtype=np.float32))
            np.testing.assert_array_equal(initial,obs)
            self.assertEqual((reward,terminated,truncated),(0.,False,True))
            self.assertTrue(info["sim_fault"])
            self.assertTrue(info["fault_abort"])
            self.assertNotIn("episode_outcome",info)
            with self.assertRaisesRegex(SimulationFault,"threshold exceeded"):
                env.reset()
