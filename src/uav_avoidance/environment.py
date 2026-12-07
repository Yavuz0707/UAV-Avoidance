"""Gymnasium interface for isolated, headless civilian simulation layouts."""

from dataclasses import dataclass, field
import math
from pathlib import Path
import time

import gymnasium as gym
import numpy as np

from .environment_contract import RewardWeights, applied_action, end_flags, observation, cpa
from .environment_contract import reward_terms
from .environment_session import GazeboEpisode, episode_fault, measured_velocity
from .errors import DataUnavailableError, ReadTimeoutError
from .functional_detectors import EpisodeTracker
from .functional_scenarios_v2 import catalog, generate

DEFAULT_FAMILIES=tuple(item["id"] for item in catalog()["families"] if item["main_comparison"])
SIM_ERRORS=(DataUnavailableError, ReadTimeoutError, OSError)


class SimulationFault(RuntimeError):
    """No valid initial observation is available from the simulator."""


class FaultBudget:
    def __init__(self,limit):
        self.limit=limit
        self.episodes=0
        self.faults=0

    def record(self,fault):
        self.episodes+=1
        self.faults+=int(fault)

    @property
    def exceeded(self):
        return bool(self.episodes) and self.faults/self.episodes>self.limit


@dataclass(frozen=True,slots=True)
class EnvironmentConfig:
    plugin: Path
    split: str="train"
    families: tuple[str,...]=DEFAULT_FAMILIES
    family_weights: tuple[float,...] | None=None
    allow_sealed_test: bool=False
    # Advisor-unconfirmed numeric defaults and hook conventions.
    cpa_horizon_s: float=10.0
    cpa_eps: float=1e-12
    margin_m: float=0.15
    slew_delta: float=0.5
    fault_fraction_limit: float=0.005
    reward: RewardWeights=field(default_factory=RewardWeights)

    def __post_init__(self):
        _check_split(self.split,self.allow_sealed_test)
        known={item["id"] for item in catalog()["families"]}
        if not self.families or len(set(self.families))!=len(self.families) or set(self.families)-known:
            raise ValueError("Choose distinct configured scenario families")
        if self.family_weights is not None:
            w=self.family_weights
            if len(w)!=len(self.families) or any(not math.isfinite(x) or x<0 for x in w) or not sum(w)>0:
                raise ValueError("Family weights must be finite, nonnegative and have a positive sum")
        cpa((0.,0.,0.),(0.,0.,0.),self.cpa_horizon_s,self.cpa_eps)
        if not math.isfinite(self.margin_m) or self.margin_m<0 or not 0<self.slew_delta<=2:
            raise ValueError("Invalid margin or normalized action slew limit")
        if not 0<=self.fault_fraction_limit<=1:
            raise ValueError("Fault fraction limit must be in [0, 1]")


def _check_split(split,allow_sealed_test):
    if split=="test" and not allow_sealed_test:
        raise PermissionError("Sealed test layouts require allow_sealed_test=True")
    if split not in {"train","validation","test"}:
        raise ValueError("Unknown environment split")


class UAVAvoidanceEnv(gym.Env):
    """One disposable Gazebo server per episode with Gymnasium's five-value step API."""

    # Advisor-unconfirmed extension marker. Geometry type stays out of the
    # fixed 36-slot contract until a separate observation version exists.
    metadata={"render_modes":[],"render_fps":10,"threat_type_extension":False}

    def __init__(self,config: EnvironmentConfig,*,action_filter=None,session_factory=GazeboEpisode,pid_file=None):
        super().__init__()
        self.config=config
        self.observation_space=gym.spaces.Box(-np.inf,np.inf,(36,),dtype=np.float32)
        self.action_space=gym.spaces.Box(-1.,1.,(3,),dtype=np.float32)
        self.action_filter=action_filter
        self._session_factory=session_factory
        self._pid_file=pid_file
        self._session=None
        self._finished=True
        self.fault_budget=FaultBudget(config.fault_fraction_limit)
        self.layout_info={}
        self.last_metrics={}
        self._last_observation=None

    def reset(self, *, seed=None, options=None):
        if self.fault_budget.exceeded:
            raise SimulationFault(f"Fault threshold exceeded: {self.fault_budget.faults}/{self.fault_budget.episodes} episodes")
        options={} if options is None else dict(options)
        unknown=set(options)-{"split","family","layout_seed"}
        if unknown:
            raise ValueError(f"Unknown reset options: {sorted(unknown)}")
        split=options.get("split",self.config.split)
        _check_split(split,self.config.allow_sealed_test)
        super().reset(seed=seed)
        family=options.get("family")
        if family is None:
            w=self.config.family_weights
            probabilities=np.array(w,dtype=float)/sum(w) if w is not None else None
            family=str(self.np_random.choice(self.config.families,p=probabilities))
        if family not in self.config.families:
            raise ValueError("Requested family is outside the configured set")
        limits=catalog()["seed_ranges"][split]
        layout_seed=options.get("layout_seed")
        if layout_seed is None:
            layout_seed=int(self.np_random.integers(limits[0],limits[1]+1))
        spec=generate(family,split,layout_seed,allow_test=self.config.allow_sealed_test)
        started=time.perf_counter()
        self.close()
        self.layout_info={"layout_id":f"{family}/{split}/{layout_seed}","family":family,
                          "split":split,"layout_seed":layout_seed}
        self.layout=spec.layout
        try:
            self._session=self._session_factory(spec,self.config.plugin,allow_sealed_test=self.config.allow_sealed_test,
                                                pid_file=self._pid_file)
            self._tracker=EpisodeTracker(self.layout,self._session.detector_hover)
            self._tick=self._session.hover
            self._distance=math.dist(self.layout.goal,self._tick.position)
            self._action=np.zeros(3,dtype=np.float32)
            data,_,self._yaw=self._observe(self._tick,self._session.hover_velocity)
        except SIM_ERRORS as error:
            self.close()
            self.fault_budget.record(True)
            raise SimulationFault(episode_fault(error)) from error
        self._last_observation=data
        self._finished=False
        self.last_metrics={"reset_wall_s":time.perf_counter()-started,"partition":self._session.partition}
        return data.copy(),dict(self.layout_info)

    def _observe(self,tick,velocity):
        return observation(self.layout,tick,velocity,horizon=self.config.cpa_horizon_s,
                           eps=self.config.cpa_eps,margin=self.config.margin_m)

    def step(self,action):
        if self._finished or self._session is None:
            raise RuntimeError("Reset before stepping a finished episode")
        proposed,applied,twist=applied_action(action,self._action,self._yaw,self.config.slew_delta,self.action_filter)
        info=self.layout_info | {"proposed_action":proposed.tolist(),"applied_action":applied.tolist(),
                                "body_twist_m_s":list(twist[:3])}
        self.last_metrics={}
        try:
            batch=self._session.step(twist)
            terminal=self._tracker.consume(batch.ticks,wall_s=batch.wall_s)
            before=time.perf_counter()
            tick=batch.tick
            obs,clearance,yaw=self._observe(tick,measured_velocity(self._tick,tick))
            obs_time=time.perf_counter()-before
        except SIM_ERRORS as error:
            self.close()
            self.fault_budget.record(True)
            return self._last_observation.copy(),0.0,False,True,info | {
                "sim_fault":True,"fault_reason":episode_fault(error),"fault_abort":self.fault_budget.exceeded}

        kind=terminal.kind if terminal else None
        # The final observation remains the exact paused boundary. The terminal
        # event time and rule come from the per-tick detector.
        distance=math.dist(self.layout.goal,tick.position)
        terms=reward_terms(self.config.reward,self._distance,distance,kind,clearance,
                           self.config.margin_m,applied,self._action)
        self._tick,self._distance,self._action,self._yaw=tick,distance,applied,yaw
        self._last_observation=obs
        self.last_metrics={"observation_wall_s":obs_time,"step_wall_s":batch.wall_s}
        info.update({"reward_terms":terms,"simulation_time_ns":tick.time_ns,"iteration":tick.iteration,
                     "yaw_rad":yaw,"altitude_m":tick.position[2],"sim_fault":False})
        terminated,truncated=end_flags(kind)
        if terminated or truncated:
            self._finished=True
            self.fault_budget.record(False)
            info["episode_outcome"]=self._tracker.outcome()
        return obs.copy(),sum(terms.values()),terminated,truncated,info

    def close(self):
        self._finished=True
        if self._session is not None:
            self._session.close()
            self._session=None
