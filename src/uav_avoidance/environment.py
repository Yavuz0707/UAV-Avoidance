"""Gymnasium interface for isolated, headless civilian simulation layouts."""

from copy import deepcopy
from dataclasses import dataclass, field
from itertools import count
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import gymnasium as gym
import numpy as np

from .environment_contract import OBSERVATION_SIZES, RewardWeights, applied_action, end_flags, observation, cpa
from .environment_contract import reward_terms
from .environment_prefetch import PreparedServer
from .environment_profile import apply_environment_profile, environment_profile
from .environment_remote import RemoteEpisode
from .environment_session import GazeboEpisode, episode_fault, measured_velocity
from .errors import DataUnavailableError, ReadTimeoutError
from .fault_journal import write_fault
from .functional_detectors import EpisodeTracker
from .functional_scenarios_v2 import catalog, generate
from .startup_telemetry import measured_start

DEFAULT_FAMILIES=tuple(item["id"] for item in catalog()["families"] if item["main_comparison"])
SIM_ERRORS=(DataUnavailableError, ReadTimeoutError, OSError)


class SimulationFault(RuntimeError):
    """No valid initial observation is available from the simulator."""


class FaultBudget:
    def __init__(self,limit):
        self.limit=limit
        self.episodes=0
        self.faults=0
        self.begin_attempt()

    def begin_attempt(self):
        self._baseline = self.episodes, self.faults

    def record(self, fault, *, episode=True):
        self.episodes+=int(episode)
        self.faults+=int(fault)

    @property
    def attempt_episodes(self):
        return self.episodes - self._baseline[0]

    @property
    def attempt_faults(self):
        return self.faults - self._baseline[1]

    @property
    def exceeded(self):
        return (self.attempt_episodes >= 50 and self.attempt_faults > 3
                and self.attempt_faults / self.attempt_episodes > self.limit)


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
    z_action_scale: float=1.0
    prefetch: bool=False
    fault_fraction_limit: float=0.005
    reward: RewardWeights=field(default_factory=RewardWeights)
    goal_diagnostics_band: float | None = None
    fault_log: Path | None = None
    retry_startup: bool = False
    startup_telemetry: Path | None = None
    observation_version: str = "v1"
    environment_version: str = "v2"
    trace_positions: bool = False

    def __post_init__(self):
        _check_split(self.split,self.allow_sealed_test)
        environment_profile(self.environment_version)
        if not isinstance(self.observation_version, str) or self.observation_version not in OBSERVATION_SIZES:
            raise ValueError(f"Unknown observation version: {self.observation_version!r}")
        band = self.goal_diagnostics_band
        if band is not None and (not math.isfinite(band) or band < 1):
            raise ValueError("The near-goal band must be at least one goal radius")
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
        if not math.isfinite(self.z_action_scale) or not 0<self.z_action_scale<=1:
            raise ValueError("Vertical action scale must be finite and in (0, 1]")
        if type(self.trace_positions) is not bool:
            raise ValueError("trace_positions must be Boolean")
        if type(self.prefetch) is not bool or type(self.retry_startup) is not bool:
            raise ValueError("Prefetch and startup retry must be explicit Booleans")
        if not 0<=self.fault_fraction_limit<=1:
            raise ValueError("Fault fraction limit must be in [0, 1]")


def _check_split(split,allow_sealed_test):
    if split=="test" and not allow_sealed_test:
        raise PermissionError("Sealed test layouts require allow_sealed_test=True")
    if split not in {"train","validation","test"}:
        raise ValueError("Unknown environment split")


def make_observation_space(config):
    return gym.spaces.Box(-np.inf, np.inf, (OBSERVATION_SIZES[config.observation_version],), dtype=np.float32)


class UAVAvoidanceEnv(gym.Env):
    """One disposable Gazebo server per episode with Gymnasium's five-value step API."""

    # Class-level defaults describe v1. Each instance advertises its selected version.
    metadata={"render_modes":[],"render_fps":10,"threat_type_extension":False}

    def __init__(self,config: EnvironmentConfig,*,action_filter=None,session_factory=GazeboEpisode,pid_file=None,
                 preparation_slots=None):
        super().__init__()
        self.config=config
        self.metadata = self.metadata | {
            "observation_version": config.observation_version,
            "threat_type_extension": config.observation_version == "v2",
        }
        self.observation_space = make_observation_space(config)
        self.action_space=gym.spaces.Box(-1.,1.,(3,),dtype=np.float32)
        self.action_filter=action_filter
        self._temporary_process_files=None
        if config.prefetch and session_factory is GazeboEpisode:
            session_factory=RemoteEpisode
            if pid_file is None:
                self._temporary_process_files=TemporaryDirectory(prefix="task139-client-")
                pid_file=Path(self._temporary_process_files.name)/"session.pid"
        self._session_factory=session_factory
        self._pid_file=pid_file
        self._session_serial=count()
        self._preparation_slots=preparation_slots
        self._prepared=PreparedServer(self._prepare_session, fault_log=config.fault_log) if config.prefetch else None
        self._session=None
        self._finished=True
        self.fault_budget=FaultBudget(config.fault_fraction_limit)
        self.layout_info={}
        self.last_metrics={}
        self._last_observation=None

    def _start_session(self, spec):
        return measured_start(self._open_session, spec, self.config.startup_telemetry)

    def _open_session(self,spec):
        path=self._pid_file
        if path is not None and self.config.prefetch:
            path=path.with_name(f"{path.name}.{next(self._session_serial)}")
        options = {"allow_sealed_test": self.config.allow_sealed_test, "pid_file": path}
        if self.config.environment_version != "v2":
            options["environment_version"] = self.config.environment_version
        if self.config.fault_log is not None and self._session_factory in (GazeboEpisode, RemoteEpisode):
            options["fault_log"] = self.config.fault_log
        return self._session_factory(spec, self.config.plugin, **options)

    def _prepare_session(self,spec):
        if self._preparation_slots is None:
            session=self._start_session(spec)
        else:
            with self._preparation_slots.claim():
                session=self._start_session(spec)
        try:
            session.suspend_prepared()
        except BaseException:
            session.close()
            raise
        return session

    def _draw(self,options,rng):
        options={} if options is None else dict(options)
        unknown=set(options)-{"split","family","layout_seed"}
        if unknown:
            raise ValueError(f"Unknown reset options: {sorted(unknown)}")
        split=options.get("split",self.config.split)
        _check_split(split,self.config.allow_sealed_test)
        family=options.get("family")
        if family is None:
            w=self.config.family_weights
            probabilities=np.array(w,dtype=float)/sum(w) if w is not None else None
            family=str(rng.choice(self.config.families,p=probabilities))
        if family not in self.config.families:
            raise ValueError("Requested family is outside the configured set")
        limits=catalog()["seed_ranges"][split]
        layout_seed=options.get("layout_seed")
        if layout_seed is None:
            layout_seed=int(rng.integers(limits[0],limits[1]+1))
        return family,split,layout_seed

    def _make_spec(self, key):
        base = generate(*key, allow_test=self.config.allow_sealed_test)
        return apply_environment_profile(base, self.config.environment_version)

    def prepare_next(self, *, seed=None, options=None):
        if self._prepared is None:
            return
        # Draw from a disposable RNG with the same state reset would use.
        rng=np.random.default_rng(seed) if seed is not None else deepcopy(self.np_random)
        key=self._draw(options,rng)
        self._prepared.prepare(key,self._make_spec(key))

    def reset(self, *, seed=None, options=None):
        if self.fault_budget.exceeded:
            raise SimulationFault(f"Fault threshold exceeded: {self.fault_budget.faults}/{self.fault_budget.episodes} episodes")
        super().reset(seed=seed)
        key=self._draw(options,self.np_random)
        family,split,layout_seed=key
        spec=self._make_spec(key)
        started=time.perf_counter()
        self._close_active()
        prefetch_fault=None
        initial_startup_fault=None
        prefetched=ready=False
        self.layout_info={"layout_id":f"{family}/{split}/{layout_seed}","family":family,
                          "split":split,"layout_seed":layout_seed}
        if self.config.environment_version != "v2":
            self.layout_info["environment_version"] = self.config.environment_version
        self.layout=spec.layout
        try:
            if self._prepared is not None:
                self._session,prefetch_fault,ready=self._prepared.take(key)
                if self._session is not None:
                    try:
                        if not self._session.is_alive():
                            raise DataUnavailableError("Gazebo server exited before the prepared layout was handed off")
                        self._session.resume_prepared()
                    except SIM_ERRORS as error:
                        self._session.close()
                        self._session=None
                        prefetch_fault=episode_fault(error)
                prefetched=self._session is not None
                if prefetch_fault is not None:
                    write_fault(self.config.fault_log, "environment_prefetch", prefetch_fault,
                                **self.layout_info)
                    self.fault_budget.record(True, episode=False)
            if self._session is None:
                if prefetch_fault is not None:
                    write_fault(self.config.fault_log, "startup_retry", prefetch_fault,
                                scored=False, **self.layout_info)
                try:
                    self._session=self._start_session(spec)
                except SIM_ERRORS as error:
                    if not self.config.retry_startup or prefetch_fault is not None:
                        raise
                    initial_startup_fault = episode_fault(error)
                    write_fault(self.config.fault_log, "startup_retry", initial_startup_fault,
                                scored=False, **self.layout_info)
                    self.fault_budget.record(True, episode=False)
                    self._session=self._start_session(spec)
            self._tracker=EpisodeTracker(self.layout,self._session.detector_hover,
                                         goal_band=self.config.goal_diagnostics_band)
            self._tick=self._session.hover
            self._distance=math.dist(self.layout.goal,self._tick.position)
            self._action=np.zeros(3,dtype=np.float32)
            data,_,self._yaw=self._observe(self._tick,self._session.hover_velocity)
        except SIM_ERRORS as error:
            write_fault(self.config.fault_log, "environment_reset", episode_fault(error),
                        **self.layout_info)
            self._close_active()
            self.fault_budget.record(True, episode=False)
            raise SimulationFault(episode_fault(error)) from error
        self._last_observation=data
        self._finished=False
        self.last_metrics={"reset_wall_s":time.perf_counter()-started,"partition":self._session.partition,
                           "prefetched":prefetched,"prefetch_ready":ready and prefetched}
        if prefetch_fault is not None:
            self.last_metrics["prefetch_fault"]=prefetch_fault
        if initial_startup_fault is not None:
            self.last_metrics["startup_retry"]=initial_startup_fault
        reset_info = dict(self.layout_info)
        if self._tracker.goal_diagnostics is not None:
            reset_info["goal_diagnostics"] = self._goal_snapshot()
        return data.copy(), reset_info

    def _goal_snapshot(self):
        diagnostic = self._tracker.goal_diagnostics
        record = diagnostic.snapshot()
        if self.config.trace_positions:
            record["position_m"] = list(diagnostic.position)
        return record

    def _observe(self,tick,velocity):
        return observation(self.layout,tick,velocity,horizon=self.config.cpa_horizon_s,
                           eps=self.config.cpa_eps,margin=self.config.margin_m,version=self.config.observation_version)

    def step(self,action):
        if self._finished or self._session is None:
            raise RuntimeError("Reset before stepping a finished episode")
        proposed,applied,twist=applied_action(action,self._action,self._yaw,self.config.slew_delta,self.action_filter,z_scale=self.config.z_action_scale)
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
            write_fault(self.config.fault_log, "environment_step", episode_fault(error),
                        **self.layout_info)
            self._close_active()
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
        if self._tracker.goal_diagnostics is not None:
            info["goal_diagnostics"] = self._goal_snapshot()
        terminated,truncated=end_flags(kind)
        if terminated or truncated:
            self._finished=True
            self.fault_budget.record(False)
            info["episode_outcome"]=self._tracker.outcome()
        return obs.copy(),sum(terms.values()),terminated,truncated,info

    def _close_active(self):
        self._finished=True
        if self._session is not None:
            self._session.close()
            self._session=None

    def close(self):
        try:
            self._close_active()
        finally:
            if self._prepared is not None:
                self._prepared.close()
                self._prepared=None
            if self._temporary_process_files is not None:
                self._temporary_process_files.cleanup()
                self._temporary_process_files=None
