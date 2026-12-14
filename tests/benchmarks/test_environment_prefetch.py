import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import applied_action
from uav_avoidance.environment_prefetch import PreparedServer
from uav_avoidance.errors import DataUnavailableError
from uav_avoidance.functional_detectors import Tick

PLUGIN=Path("/plugin.so")
FAMILY="s1_static"


class StubSession:
    def __init__(self,spec):
        self.hover=Tick(0,0,0,spec.layout.start,(0.,0.,0.,1.))
        self.detector_hover=self.hover
        self.hover_velocity=(0.,0.,0.)
        self.partition=str(spec.layout.seed)
        self.alive=True

    def suspend_prepared(self):
        pass

    def resume_prepared(self):
        pass

    def is_alive(self):
        return self.alive

    def close(self):
        self.alive=False


def configuration(**opts):
    return EnvironmentConfig(PLUGIN,split="validation",families=(FAMILY,),**opts)


class PrefetchTests(unittest.TestCase):
    def test_peek_does_not_consume_unseeded_layout_draws(self):
        session=lambda spec,*args,**kw:StubSession(spec)
        with UAVAvoidanceEnv(configuration(),session_factory=session) as fresh, \
                UAVAvoidanceEnv(configuration(prefetch=True),session_factory=session) as warm:
            self.assertEqual(fresh.reset(seed=7)[1],warm.reset(seed=7)[1])
            for _ in range(5):
                warm.prepare_next()
                a,b=fresh.reset(),warm.reset()
                self.assertEqual(a[1],b[1])
                np.testing.assert_array_equal(a[0],b[0])
                self.assertTrue(warm.last_metrics["prefetched"])

    def test_failed_preparation_falls_back_to_same_spec(self):
        seen=[]
        def create(spec,*args,**kwargs):
            seen.append(spec.layout.seed)
            if len(seen)==1:
                raise DataUnavailableError("synthetic preparation fault")
            return StubSession(spec)
        fault_log = Path(self.enterContext(TemporaryDirectory())) / "worker-faults.jsonl"
        with UAVAvoidanceEnv(configuration(prefetch=True, fault_log=fault_log),session_factory=create) as env:
            env.prepare_next(seed=7)
            _,info=env.reset(seed=7)
            self.assertEqual(seen,[info["layout_seed"]]*2)
            self.assertIn("preparation fault",env.last_metrics["prefetch_fault"])
            self.assertFalse(env.last_metrics["prefetched"])
            self.assertEqual(env.fault_budget.faults,1)
        entries = [json.loads(line) for line in fault_log.read_text().splitlines()]
        self.assertEqual([row["stage"] for row in entries], ["environment_prefetch", "startup_retry"])
        self.assertFalse(entries[-1]["scored"])

    def test_fresh_startup_retries_once_without_redrawing(self):
        seen = []
        fault_log = Path(self.enterContext(TemporaryDirectory())) / "worker-faults.jsonl"

        def create(spec, *args, **kwargs):
            seen.append(spec.layout.seed)
            if len(seen) == 1:
                raise DataUnavailableError("synthetic fresh failure")
            return StubSession(spec)

        with UAVAvoidanceEnv(configuration(retry_startup=True, fault_log=fault_log),
                             session_factory=create) as retry, \
                UAVAvoidanceEnv(configuration(), session_factory=lambda spec, *a, **k: StubSession(spec)) as baseline:
            retry_observation, retry_info = retry.reset(seed=123)
            baseline_observation, baseline_info = baseline.reset(seed=123)
            self.assertEqual(seen, [retry_info["layout_seed"]] * 2)
            self.assertEqual(retry_info, baseline_info)
            self.assertEqual(retry.np_random.bit_generator.state, baseline.np_random.bit_generator.state)
            self.assertEqual((retry.fault_budget.episodes, retry.fault_budget.faults), (0, 1))
            np.testing.assert_array_equal(retry_observation, baseline_observation)
        event, = map(json.loads, fault_log.read_text().splitlines())
        self.assertEqual(event["stage"], "startup_retry")
        self.assertFalse(event["scored"])

    def test_failed_retry_terminates_startup_after_two_attempts(self):
        from uav_avoidance.environment import SimulationFault

        attempts = []

        def fail(spec, *args, **kwargs):
            attempts.append(spec.layout.seed)
            raise DataUnavailableError("synthetic permanent failure")

        with UAVAvoidanceEnv(configuration(retry_startup=True), session_factory=fail) as env:
            with self.assertRaisesRegex(SimulationFault, "permanent failure"):
                env.reset(seed=123)
            self.assertEqual(len(attempts), 2)
            self.assertEqual(attempts[0], attempts[1])
            self.assertEqual((env.fault_budget.episodes, env.fault_budget.faults), (0, 2))

    def test_dead_prepared_server_is_replaced(self):
        sessions=[]
        def create(spec,*args,**kw):
            result=StubSession(spec)
            if not sessions:
                result.close()
            sessions.append(result)
            return result
        with UAVAvoidanceEnv(configuration(prefetch=True),session_factory=create) as env:
            env.prepare_next(seed=11)
            env.reset(seed=11)
            self.assertEqual(len(sessions),2)
            self.assertIn("exited",env.last_metrics["prefetch_fault"])

    def test_unused_prepared_server_is_closed(self):
        entered=Event()
        class Item:
            closed=False
            def close(self):
                self.closed=True
        item=Item()
        def create(spec):
            entered.set()
            return item
        pool=PreparedServer(create)
        pool.prepare(("a",),object())
        self.assertTrue(entered.wait(1))
        pool.close()
        self.assertTrue(item.closed)


class AltitudeScaleTests(unittest.TestCase):
    def test_quarter_scale_is_applied_before_slew_in_normalized_space(self):
        previous=np.zeros(3,dtype=np.float32)
        proposed,actual,vel=applied_action([1.,1.,1.],previous,0.,.5,None,z_scale=.25)
        np.testing.assert_array_equal(proposed,[1.,1.,1.])
        np.testing.assert_array_equal(actual,[.5,.5,.25])
        self.assertEqual(vel,(.25,.25,.125,0.))

    def test_defaults_and_invalid_values(self):
        config=configuration()
        self.assertEqual(config.z_action_scale,1.)
        self.assertFalse(config.prefetch)
        for scale in (0.,1.01,float("nan")):
            with self.assertRaises(ValueError):
                configuration(z_action_scale=scale)
