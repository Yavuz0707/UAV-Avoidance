"""Fail-closed physics-tick ingestion and simulator-independent episode measurements."""

from dataclasses import asdict, dataclass
import math
from os import SEEK_CUR
from pathlib import Path
import time

from .goal_diagnostics import GoalDiagnostics
from .errors import DataUnavailableError, ReadTimeoutError
from .functional_scenarios import BODY_RADIUS, Layout, Vec, Volume, interval

STEP_NS = 4_000_000
PRIORITY = {"physical_collision": 0, "restricted_zone": 1, "flight_boundary": 2, "goal": 3, "timeout": 4}
ROTOR_CENTERS = ((0.13,-0.22),(-0.13,0.20),(0.13,0.22),(-0.13,-0.20))


@dataclass(frozen=True, slots=True)
class Tick:
    epoch: int
    iteration: int
    time_ns: int
    position: Vec
    orientation: tuple[float, float, float, float]
    moving: tuple[float, ...] | None = None
    pairs: tuple[tuple[str, str], ...] = ()


def parse_tick(line: bytes):
    fields = line.decode().rstrip("\n").split("\t")
    try:
        epoch, iteration, stamp = map(int, fields[:3])
        coordinates = tuple(map(float,fields[3].split(",")))
        moving = None if fields[4]=="-" else tuple(map(float,fields[4].split(",")))
        count = int(fields[5])
        if (len(coordinates) != 7 or len(fields) % 2 or
            (moving is not None and len(moving) != 7) or
            not all(map(math.isfinite,coordinates+(moving or ())))):
            raise ValueError("Missing pose or malformed contact pair")
        pairs = tuple(sorted(set(zip(fields[6::2], fields[7::2], strict=True)))) if len(fields) > 6 else ()
        if count != 5 or any(not a or not b or not (a.startswith("x3::") or b.startswith("x3::")) for a,b in pairs):
            raise ValueError(f"Missing X3 contact providers ({count}) or unresolved collision name: {pairs}")
        return Tick(epoch,iteration,stamp,coordinates[:3],coordinates[3:],moving,pairs)
    except (IndexError, ValueError) as error:
        raise DataUnavailableError(f"Invalid functional ledger tick: {error}") from error


class Ledger:
    """Read each expected tick exactly once; absence of a row is never a clear step."""

    def __init__(self, path: Path):
        self._file = path.open("rb")

    def close(self):
        self._file.close()

    def read(self, *, epoch, before, end, timeout=2.0):
        deadline=time.monotonic()+timeout
        ticks=[]
        for expected in range(before.iterations+1,end.iterations+1):
            while time.monotonic()<deadline:
                line=self._file.readline()
                if line.endswith(b"\n"):
                    break
                if line:
                    self._file.seek(-len(line), SEEK_CUR)
                time.sleep(0.0005)
            else:
                raise ReadTimeoutError(f"Missing functional ledger tick {expected}")
            tick=parse_tick(line)
            time_ns=before.timestamp.nanoseconds+(expected-before.iterations)*STEP_NS
            if (tick.epoch,tick.iteration,tick.time_ns)!=(epoch,expected,time_ns):
                raise DataUnavailableError(
                    f"Expected ledger epoch/iteration/time {epoch}/{expected}/{time_ns}, "
                    f"got {tick.epoch}/{tick.iteration}/{tick.time_ns}")
            ticks.append(tick)
        if not ticks or ticks[-1].time_ns != end.timestamp.nanoseconds or not end.paused:
            raise DataUnavailableError("Ledger does not end at the verified paused boundary")
        return ticks


def point_at(a,b,f):
    return tuple(x+(y-x)*f for x,y in zip(a,b,strict=True))


def swept_sphere(a,b,center,radius):
    offset=[x-y for x,y in zip(a,center,strict=True)]
    delta=[y-x for x,y in zip(a,b,strict=True)]
    c=sum(x*x for x in offset)-radius**2
    if c <= 0:
        return 0.0
    aa=sum(x*x for x in delta)
    bb=2*sum(x*y for x,y in zip(offset,delta,strict=True))
    disc=bb*bb-4*aa*c
    if aa and disc>=0:
        enter=(-bb-math.sqrt(disc))/(2*aa)
        if 0 <= enter <= 1:
            return enter
    return None


def penetration(volume, a, b, overlap):
    """Estimate deepest proxy penetration over the intersecting segment."""
    lo,hi=overlap
    for _ in range(32):
        left=lo+(hi-lo)/3
        right=hi-(hi-lo)/3
        if volume.clearance(point_at(a,b,left),BODY_RADIUS) < volume.clearance(point_at(a,b,right),BODY_RADIUS):
            hi=right
        else:
            lo=left
    return max(0.0,-volume.clearance(point_at(a,b,(lo+hi)/2),BODY_RADIUS))


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    time_ns: int
    identifier: str
    depth_m: float | None = None
    pairs: tuple[tuple[str, str], ...] = ()


def tick_events(layout: Layout, before: Tick, after: Tick, start_ns: int):
    """Events on the piecewise-linear pose segment and its closing physics tick."""
    a,b=before.position,after.position
    def timestamp(fraction):
        return before.time_ns+round((after.time_ns-before.time_ns)*fraction)

    contacts=tuple((x,y) for x,y in after.pairs if x.startswith("x3::") != y.startswith("x3::"))
    if contacts:
        other = [y if x.startswith("x3::") else x for x,y in contacts]
        # The tracker starts airborne; the ground is a physical obstacle after that.
        yield Event("physical_collision",after.time_ns,other[0].split("::",1)[0],pairs=contacts)
    for zone in layout.zones:
        hit=interval(zone,a,b,BODY_RADIUS)
        if hit:
            yield Event("restricted_zone",timestamp(hit[0]),zone.identifier,penetration(zone,a,b,hit))
    for axis,low,high in zip(range(3),layout.lower,layout.upper,strict=True):
        for side,limit,sign in (("min",low+BODY_RADIUS,-1),("max",high-BODY_RADIUS,1)):
            d0,d1=sign*(a[axis]-limit),sign*(b[axis]-limit)
            if d0>0 or d1>0:
                fraction=0.0 if d0>=0 else -d0/(d1-d0)
                yield Event("flight_boundary",timestamp(fraction),f"{'xyz'[axis]}_{side}",max(d0,d1))
    goal=swept_sphere(a,b,layout.goal,layout.goal_radius)
    if goal is not None:
        yield Event("goal",timestamp(goal),"destination")
    cutoff=start_ns+round(layout.timeout_s*1e9)
    if after.time_ns>=cutoff:
        yield Event("timeout",cutoff,"time_limit")


def obstacles(layout, tick):
    moving = ()
    if layout.motion:
        if tick.moving is None:
            raise DataUnavailableError("Moving collision geometry has no measured pose")
        model = layout.motion.volume
        moving = (Volume(model.identifier,model.shape,tick.moving[:3],model.half),)
    return (*layout.solids,*moving)


class EpisodeTracker:
    def __init__(self, layout: Layout, hover: Tick, *, goal_band=None):
        self.layout = layout
        self.previous = hover
        self.start_ns = hover.time_ns
        self.path_length_m = 0.0
        self.minimum_clearance_m = None
        self.minimum_ground_clearance_m = None
        self.minimum_zone_boundary_distance_m = None
        self.decisions = 0
        self.decision_timing = []
        self.event = None
        self.goal_diagnostics = (
            GoalDiagnostics(layout.goal, layout.goal_radius, goal_band * layout.goal_radius,
                            hover.position, hover.time_ns)
            if goal_band is not None else None
        )
        self._sample_clearance(hover)

    def _sample_clearance(self, tick):
        ground = tick.position[2]-BODY_RADIUS
        self.minimum_ground_clearance_m = (ground if self.minimum_ground_clearance_m is None
                                           else min(ground,self.minimum_ground_clearance_m))
        distances=[obj.clearance(tick.position)-BODY_RADIUS for obj in obstacles(self.layout,tick)]
        if distances:
            value=min(distances)
            self.minimum_clearance_m=value if self.minimum_clearance_m is None else min(value,self.minimum_clearance_m)
        zones=[abs(zone.clearance(tick.position,BODY_RADIUS)) for zone in self.layout.zones]
        if zones:
            value=min(zones)
            self.minimum_zone_boundary_distance_m=(value if self.minimum_zone_boundary_distance_m is None
                                                    else min(value,self.minimum_zone_boundary_distance_m))

    def consume(self, ticks, *, wall_s):
        if self.event is not None or not ticks:
            raise ValueError("Expected a nonempty batch in an active episode")
        self.decisions += 1
        self.decision_timing.append({"wall_s": wall_s, "start_ns": self.previous.time_ns,
                                     "end_ns": ticks[-1].time_ns, "start_iteration": self.previous.iteration,
                                     "end_iteration": ticks[-1].iteration})
        for tick in ticks:
            if (tick.epoch!=self.previous.epoch or tick.iteration!=self.previous.iteration+1
                or tick.time_ns!=self.previous.time_ns+STEP_NS):
                raise DataUnavailableError("Nonconsecutive physics evidence")
            events = list(tick_events(self.layout, self.previous, tick, self.start_ns))
            hazards = [event for event in events if PRIORITY[event.kind] < PRIORITY["goal"]]
            if hazards and any(event.kind == "goal" for event in events):
                # A physical event is timestamped to the closing physics tick.
                # A goal within the same interval cannot certify safe arrival.
                events = [event for event in events if event.kind != "goal"]
            self.event = min(events, key=lambda event: (event.time_ns, PRIORITY[event.kind], event.identifier),
                             default=None)
            fraction=(self.event.time_ns-self.previous.time_ns)/STEP_NS if self.event else 1.0
            self.path_length_m += math.dist(self.previous.position,tick.position)*fraction
            if self.goal_diagnostics is not None:
                position = point_at(self.previous.position, tick.position, fraction)
                time_ns = self.event.time_ns if self.event else tick.time_ns
                self.goal_diagnostics.consume(position, time_ns)
            self.previous=tick
            if self.event:
                if self.event.kind=="restricted_zone":
                    self.minimum_zone_boundary_distance_m=0.0
                break
        self._sample_clearance(self.previous)
        return self.event

    def outcome(self):
        # D2 (advisor-unconfirmed). A first zone violation censors the
        # continuation needed to measure zone-ignored arrival.
        arrived = self.event is not None and self.event.kind == "goal"
        thesis_censored = self.event is not None and self.event.kind == "restricted_zone"
        return {"outcome": self.event.kind if self.event else "incomplete",
                "safe_success": arrived,
                "safe_success_strict": arrived,
                "safe_success_thesis": arrived,
                "thesis_continuation_censored": thesis_censored,
                "terminal": asdict(self.event) if self.event else None,
                "time_to_terminal_ns": self.event.time_ns-self.start_ns if self.event else None,
                "path_length_m": self.path_length_m,
                "minimum_clearance_m": self.minimum_clearance_m,
                "minimum_ground_clearance_m": self.minimum_ground_clearance_m,
                "minimum_zone_boundary_distance_m": self.minimum_zone_boundary_distance_m,
                "decisions": self.decisions,"decision_timing": self.decision_timing}


def analytic_gaps(layout, tick):
    """Lower-bound clearance for the upright, yaw-aware stock X3 primitives."""
    x, y, z = tick.position
    qx, qy, qz, qw = tick.orientation
    yaw = math.atan2(2*(qw*qz+qx*qy), 1-2*(qy*qy+qz*qz))
    c, s = math.cos(yaw), math.sin(yaw)
    gaps = {}

    def combine(horizontal, vertical):
        return math.hypot(max(0, horizontal), max(0, vertical)) + min(max(horizontal, vertical), 0)

    for obj in obstacles(layout, tick):
        ox, oy, oz = obj.center
        hx, hy, hz = obj.half
        dx, dy = ox-x, oy-y
        local_x, local_y = c*dx+s*dy, -s*dx+c*dy
        base = 0.235
        if obj.shape == "box":
            base_xy = max(
                abs(dx)-hx-base*(abs(c)+abs(s)), abs(dy)-hy-base*(abs(c)+abs(s)),
                abs(local_x)-base-hx*abs(c)-hy*abs(s), abs(local_y)-base-hx*abs(s)-hy*abs(c),
            )
        else:
            base_xy = math.hypot(max(0, abs(local_x)-base), max(0, abs(local_y)-base))-hx
        gap = combine(base_xy, abs(oz-z)-hz-0.055)
        for rx, ry in ROTOR_CENTERS:
            vx, vy = dx-c*rx+s*ry, dy-s*rx-c*ry
            if obj.shape == "box":
                rotor_xy = math.hypot(max(0, abs(vx)-hx), max(0, abs(vy)-hy))-0.1
            else:
                rotor_xy = math.hypot(vx, vy)-hx-0.1
            gap = min(gap, combine(rotor_xy, abs(oz-(z+0.023))-hz-0.0025))
        gaps[obj.identifier] = gap
    return gaps


def analytic_pairs(layout, tick):
    return tuple(name for name, gap in analytic_gaps(layout, tick).items() if gap <= 0)
