"""Numeric observation, action, and reward contracts for the isolated simulator."""

from dataclasses import dataclass, fields, replace
import math

import numpy as np

from .errors import DataUnavailableError
from .functional_scenarios import BODY_RADIUS


OBSERVATION_SIZES = {"v1": 36, "v2": 42}


@dataclass(frozen=True, slots=True)
class RewardWeights:
    # Advisor-unconfirmed placeholders. No tuning is performed here.
    progress: float = 1.0
    goal: float = 5.0
    collision: float = 5.0
    zone: float = 4.0
    boundary: float = 4.0
    safety_margin: float = 0.15
    action_change: float = 0.05
    time: float = 0.01

    def __post_init__(self):
        if any(not math.isfinite(getattr(self,item.name)) or getattr(self,item.name)<0 for item in fields(self)):
            raise ValueError("Reward weights must be finite and nonnegative")


def cpa(p, v, H=10.0, eps=1e-12):
    """Return horizon-limited closest-approach time and distance in SI units."""
    if not math.isfinite(H) or not math.isfinite(eps) or H < 0 or eps <= 0:
        raise ValueError("CPA requires a finite nonnegative horizon and a positive finite epsilon")
    speed2 = sum(x*x for x in v)
    t = min(H,max(0.0,-sum(x*y for x,y in zip(p,v,strict=True))/(speed2+eps)))
    return t,math.hypot(*(x+t*y for x,y in zip(p,v,strict=True)))


def attitude(q):
    x,y,z,w=q
    roll=math.atan2(2*(w*x+y*z),1-2*(x*x+y*y))
    pitch=math.asin(max(-1.0,min(1.0,2*(w*y-z*x))))
    yaw=math.atan2(2*(w*z+x*y),1-2*(y*y+z*z))
    return roll,pitch,yaw


def nearest_surface(obj, point):
    """Return a vector to the nearest surface and signed center-to-surface distance."""
    p=tuple(x-y for x,y in zip(point,obj.center,strict=True))
    a,b,h=obj.half
    if obj.shape=="box":
        dims=(a,b,h)
        closest=[max(-d,min(d,x)) for x,d in zip(p,dims,strict=True)]
        if all(abs(x)<=d for x,d in zip(p,dims,strict=True)):
            face=min(range(3),key=lambda i:dims[i]-abs(p[i]))
            closest[face]=math.copysign(dims[face],p[face])
    else:
        r=math.hypot(*p[:2])
        factor=min(1.0,a/r) if r else 1.0
        closest=[p[0]*factor,p[1]*factor,max(-h,min(h,p[2]))]
        if r<=a and abs(p[2])<=h:
            if a-r <= h-abs(p[2]):
                closest[:2]=[a*p[0]/r,a*p[1]/r] if r else [a,0.]
            else:
                closest[2]=math.copysign(h,p[2])
    return tuple(x-y for x,y in zip(closest,p,strict=True)),obj.clearance(point)


def _opening_geometry(lower, upper, label):
    lower_edge = lower.center[1] + lower.half[1]
    upper_edge = upper.center[1] - upper.half[1]
    width = upper_edge - lower_edge
    if not math.isfinite(width) or width <= 0.0:
        raise DataUnavailableError(f"{label} requires a positive finite width")
    return (lower_edge + upper_edge) / 2, width


def passage_features(layout, position):
    """Return world-frame XY offset and inner width of the visible opening in metres."""
    walls = {obj.identifier: obj for obj in layout.solids}
    pairs = getattr(layout, "passage_pairs", ())
    if pairs:
        # The OOD corridor shares one side. Report the first gate whose
        # trailing face has not passed the observer, using its outer wall's plane.
        for lower_id, outer_id in pairs:
            lower, outer = walls[lower_id], walls[outer_id]
            if position[0] <= outer.center[0] + outer.half[0]:
                center, width = _opening_geometry(lower, outer, "OOD opening")
                return outer.center[0] - position[0], center - position[1], width
        return 0.0, 0.0, 0.0
    if layout.family != "s2_narrow_passage":
        return 0.0, 0.0, 0.0
    lower, upper = walls.get("wall_lower"), walls.get("wall_upper")
    if (lower is None or upper is None or lower.shape != "box" or upper.shape != "box"
            or lower.center[0] != upper.center[0] or lower.half[0] != upper.half[0]):
        raise DataUnavailableError("S2 opening requires two aligned passage walls")
    center, width = _opening_geometry(lower, upper, "S2 opening")
    return lower.center[0] - position[0], center - position[1], width


def observation(layout, tick, velocity, *, horizon, eps, margin, version="v1"):
    """Build the selected observation and its shared threat clearance and yaw."""
    if version not in OBSERVATION_SIZES:
        raise ValueError(f"Unknown observation version: {version!r}")
    static_speed = (0.0, 0.0, 0.0)
    metadata = [(obj, static_speed, False) for obj in layout.solids]
    metadata.extend((obj, static_speed, True) for obj in layout.zones)
    if layout.motion:
        if tick.moving is None:
            raise DataUnavailableError("Active moving threat has no exact-boundary pose")
        motion=layout.motion
        moving=motion.at(tick.time_ns)
        moving=replace(moving,center=tick.moving[:3])
        stamp=tick.time_ns/1e9
        speed=motion.velocity if motion.delay_s<=stamp<motion.delay_s+motion.duration_s else (0.,0.,0.)
        metadata.append((moving,speed,False))
    if len(metadata)>3:
        raise ValueError("The thesis observation accepts at most three threats")

    roll,pitch,yaw=attitude(tick.orientation)
    values=np.zeros(OBSERVATION_SIZES[version],dtype=np.float32)
    values[:9]=(*(a-b for a,b in zip(layout.goal,tick.position,strict=True)),*velocity,tick.position[2],roll,pitch)
    rows=[]
    for item,speed,is_zone in metadata:
        relative,clearance=nearest_surface(item,tick.position)
        rel_v=tuple(a-b for a,b in zip(speed,velocity,strict=True))
        time,distance=cpa(relative,rel_v,horizon,eps)
        # Advisor-unconfirmed: order by geometric distance and use clearance for the CPA slot.
        rows.append((abs(clearance),item.identifier,clearance-BODY_RADIUS,
                     (*relative,*rel_v,time,distance-BODY_RADIUS-margin,1.0),is_zone))
    rows.sort()
    for index,(_,_,_,row,_) in enumerate(rows):
        values[9+index*9:18+index*9]=row
    if version == "v2":
        for index, (_, _, _, _, is_zone) in enumerate(rows):
            values[36+index] = is_zone
        values[39:42] = passage_features(layout, tick.position)
    if not np.isfinite(values).all():
        raise DataUnavailableError("Observation contains a nonfinite measurement")
    return values,min((row[2] for row in rows),default=None),yaw


def world_to_body(world, yaw, scale=0.5):
    x,y,z=map(float,world)
    c,s=math.cos(yaw),math.sin(yaw)
    return scale*(c*x+s*y),scale*(-s*x+c*y),scale*z,0.0


def applied_action(proposed, previous, yaw, slew, action_filter, *, z_scale=1.0):
    proposed=np.array(proposed,dtype=np.float32,copy=True)
    if proposed.shape!=(3,) or not np.isfinite(proposed).all() or np.any(np.abs(proposed)>1):
        raise ValueError("Expected three finite normalized action components in [-1, 1]")
    filtered=proposed if action_filter is None else np.asarray(action_filter(proposed.copy()),dtype=np.float32)
    if filtered.shape!=(3,) or not np.isfinite(filtered).all() or np.any(np.abs(filtered)>1):
        raise ValueError("Action filter must return three finite normalized components in [-1, 1]")
    # Advisor-unconfirmed experimental scale. Apply before the slew limit.
    filtered=np.multiply(filtered,(1.,1.,z_scale),dtype=np.float32)
    action=np.clip(filtered,previous-slew,previous+slew)
    return proposed,action,world_to_body(action,yaw)


def reward_terms(weights, old_distance, new_distance, event, clearance, margin, action, previous):
    return {
        "progress":weights.progress*(old_distance-new_distance),
        "goal":weights.goal*int(event=="goal"),
        "collision":-weights.collision*int(event=="physical_collision"),
        "zone":-weights.zone*int(event=="restricted_zone"),
        "boundary":-weights.boundary*int(event=="flight_boundary"),
        "safety_margin":-weights.safety_margin*int(clearance is not None and clearance<margin),
        "action_change":-weights.action_change*float(np.linalg.norm(action-previous)),
        "time":-weights.time,
    }


def end_flags(event, *, fault=False):
    return event in {"goal","physical_collision","restricted_zone","flight_boundary"} and not fault, fault or event=="timeout"
