"""Lifecycle and exact-boundary evidence for a disposable Gazebo layout."""

from dataclasses import dataclass
import math
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
from uuid import uuid4
from xml.etree import ElementTree as ET

from .adapters.x3_control import X3Control
from .environment_profile import (
    V3_HOVER_ALTITUDE_TOLERANCE_M, V3_HOVER_SPAN_TOLERANCE_M, V3_HOVER_SPEED_TOLERANCE_M_S,
    V3_HOVER_WINDOW_TICKS, environment_profile,
)
from .errors import DataUnavailableError, ReadTimeoutError
from .fault_journal import write_fault
from .functional_detectors import Ledger, Tick
from .functional_scenarios import ROOT
from .functional_scenarios_v2 import materialize


@dataclass(frozen=True, slots=True)
class Boundary:
    ticks: tuple[Tick, ...]
    wall_s: float
    tick: Tick


def add_paused_journal(document, path, *, active_path=None, plugin=None):
    world=document.find("world")
    journal=world.find("./plugin[@name='uav_avoidance::FunctionalLedger']")
    if journal is None:
        journal=ET.SubElement(world,"plugin",name="uav_avoidance::FunctionalLedger",filename=str(plugin))
        ET.SubElement(journal,"path").text=str(active_path)
    ET.SubElement(journal,"boundary_path").text=str(path)


class PausedJournal:
    """Require a native paused-phase record at the verified iteration and time."""

    def __init__(self,path):
        self._file=path.open("rb")

    def close(self):
        self._file.close()

    def read(self,expected,*,epoch=0,discard_earlier=False,timeout_s=2.0):
        deadline=time.monotonic()+timeout_s
        key=epoch,expected.iterations,expected.timestamp.nanoseconds
        if not expected.paused:
            raise DataUnavailableError("Expected a paused world boundary")
        while time.monotonic()<deadline:
            line=self._file.readline()
            if not line.endswith(b"\n"):
                if line:
                    self._file.seek(-len(line),os.SEEK_CUR)
                time.sleep(0.0005)
                continue
            try:
                a,b,c,pose,mover=line.decode("ascii").rstrip("\n").split("\t")
                actual=int(a),int(b),int(c)
                xyzq=tuple(map(float,pose.split(",")))
                motion=None if mover=="-" else tuple(map(float,mover.split(",")))
            except (UnicodeError,ValueError) as error:
                raise DataUnavailableError(f"Invalid paused pose row: {error}") from error
            if len(xyzq)!=7 or (motion is not None and len(motion)!=7) or not all(map(math.isfinite,xyzq+(motion or ()))):
                raise DataUnavailableError("Malformed paused pose")
            if discard_earlier and actual[0]==epoch and actual[1]<expected.iterations and actual[2]<key[2]:
                continue
            if actual!=key:
                raise DataUnavailableError(f"Paused pose does not match exact boundary {key}: {actual}")
            return Tick(*actual,xyzq[:3],xyzq[3:],motion)
        raise ReadTimeoutError(f"Missing native paused pose at {key}")


def measured_velocity(earlier, later):
    interval=(later.time_ns-earlier.time_ns)/1e9
    if interval<=0 or earlier.epoch!=later.epoch:
        raise DataUnavailableError("Cannot differentiate a stale or reset pose")
    return tuple((x-y)/interval for x,y in zip(later.position,earlier.position,strict=True))


def signal_group(pid, signal_number):
    try:
        os.killpg(pid,signal_number)
    except ProcessLookupError:
        pass


class GazeboEpisode:
    """Fresh server and journal per layout. Every pose comes from its physics tick."""

    SETTLE_S=0.025
    STEPS=25

    def __init__(self, spec, plugin, *, allow_sealed_test=False, verification="light",
                 pid_file=None, fault_log=None, environment_version="v2"):
        if spec.layout.split=="test" and not allow_sealed_test:
            raise PermissionError("Sealed test simulations require explicit opt-in")
        profile = environment_profile(environment_version)
        self.partition=f"task138-{uuid4().hex}"
        self._temp=tempfile.TemporaryDirectory(prefix="task138-world-")
        self._pid_file=pid_file
        self._fault_log = fault_log
        self._layout = spec.layout
        self.control=self.ledger=self.paused=self.process=None
        self._log=None
        self._suspended=False
        folder=Path(self._temp.name)
        world=folder/"functional.sdf"
        log_path=folder/"gazebo.log"
        log_path.touch()
        self._log_path=log_path
        journal=folder/"ticks.tsv"
        paused_path=folder/"paused.tsv"
        started=time.perf_counter()
        try:
            data=materialize(spec,plugin=Path(plugin).resolve(),ledger=journal,allow_test=allow_sealed_test)
            document=ET.fromstring(data)
            add_paused_journal(document,paused_path)
            world.write_bytes(b"<?xml version='1.0'?>\n<!-- Task 13.8 disposable copy -->\n"
                              +ET.tostring(document,encoding="utf-8"))
            env=os.environ | {"GZ_PARTITION":self.partition,"GZ_IP":"127.0.0.1",
                              "GZ_SIM_RESOURCE_PATH":str(ROOT/"assets/drones")}
            self._log=log_path.open("wb")
            self.process=subprocess.Popen(["gz","sim","-s","-v","3","--seed","42",str(world)],
                                          stdout=self._log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
            if self._pid_file:
                self._pid_file.write_text(str(self.process.pid),encoding="ascii")
            self.control=X3Control("functional_x3",partition=self.partition,verification=verification,
                                   audit_every=100,timeout_s=12.0)
            self.ledger=Ledger(journal)
            self.paused=PausedJournal(paused_path)
            begin=self.control.pause()
            if begin.iterations!=0 or begin.timestamp.nanoseconds!=0:
                raise DataUnavailableError("Fresh layout did not begin paused at iteration zero")
            self.control.send_twist(0,0,profile.climb_speed_m_s,0)
            time.sleep(.05)
            self.control.step(1000)
            self.control.send_twist(0,0,0,0)
            time.sleep(.05)
            end=self.control.step(650)
            ticks=self.ledger.read(epoch=0,before=begin,end=end)
            self.detector_hover=ticks[-1]
            self.hover=self.paused.read(end,discard_earlier=True)
            self.hover_velocity=measured_velocity(ticks[-2],self.hover)
            if not 0.38<=self.hover.position[2]<=0.70 or self.detector_hover.pairs:
                raise DataUnavailableError("Fresh layout did not reach a valid hover")
            if environment_version == "v3":
                recent_altitudes = [tick.position[2] for tick in ticks[-V3_HOVER_WINDOW_TICKS:]]
                if (abs(self.hover.position[2]-profile.altitude_m) > V3_HOVER_ALTITUDE_TOLERANCE_M
                        or abs(self.hover_velocity[2]) > V3_HOVER_SPEED_TOLERANCE_M_S
                        or max(recent_altitudes)-min(recent_altitudes) > V3_HOVER_SPAN_TOLERANCE_M):
                    raise DataUnavailableError("Environment v3 warmup did not settle at the configured altitude")
            self.startup_wall_s=time.perf_counter()-started
            self._boundary=end
        except BaseException as error:
            try:
                if isinstance(error, Exception):
                    self.record_failure("startup", error)
            finally:
                self.close()
            raise

    def record_failure(self, operation, error):
        if self._fault_log is None:
            return
        with self._log_path.open("rb") as stream:
            stream.seek(max(0, self._log_path.stat().st_size - 4096))
            tail = stream.read(4096).decode("utf-8", errors="replace")
        exit_code = self.process.poll() if self.process is not None else None
        write_fault(self._fault_log, "gazebo_" + operation, episode_fault(error),
                    partition=self.partition, family=self._layout.family, split=self._layout.split,
                    layout_seed=self._layout.seed, gazebo_exit_code=exit_code, gazebo_log_tail=tail)

    def suspend_prepared(self):
        """Hold preparation at its already verified boundary without burning CPU."""
        if not self.is_alive() or not self._boundary.paused:
            raise DataUnavailableError("Cannot suspend an unavailable or running prepared layout")
        signal_group(self.process.pid,signal.SIGSTOP)
        self._suspended=True

    def resume_prepared(self):
        if not self._suspended:
            return
        signal_group(self.process.pid,signal.SIGCONT)
        self._suspended=False
        previous=self._boundary
        observed=self.control.pause()
        if (observed.iterations,observed.timestamp)!=(previous.iterations,previous.timestamp):
            raise DataUnavailableError("Prepared layout changed its verified paused boundary")
        self._boundary=observed

    def is_alive(self):
        return self.process is not None and self.process.poll() is None

    def step(self, twist):
        if not self.is_alive():
            raise DataUnavailableError("Gazebo server exited before the decision")
        started=time.perf_counter()
        self.control.send_twist(*twist)
        time.sleep(self.SETTLE_S)
        after=self.control.step(self.STEPS)
        ticks=self.ledger.read(epoch=0,before=self._boundary,end=after)
        pose=self.paused.read(after)
        self._boundary=after
        return Boundary(tuple(ticks),time.perf_counter()-started,pose)

    def close(self):
        if self.control is not None:
            self.control.close()
            self.control=None
        if self.ledger is not None:
            self.ledger.close()
            self.ledger=None
        if self.paused is not None:
            self.paused.close()
            self.paused=None
        if self.process is not None:
            if self.process.poll() is None:
                if self._suspended:
                    signal_group(self.process.pid,signal.SIGCONT)
                    self._suspended=False
                signal_group(self.process.pid,signal.SIGINT)
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    signal_group(self.process.pid,signal.SIGKILL)
                    self.process.wait(timeout=4)
            if self._pid_file:
                self._pid_file.unlink(missing_ok=True)
            self.process=None
        if self._log is not None:
            self._log.close()
            self._log=None
        self._temp.cleanup()


def episode_fault(error):
    return f"{type(error).__name__}: {error}"
