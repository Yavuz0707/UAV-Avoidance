"""Versioned civilian scene geometry and static/timed feasibility certificates."""

import argparse
from dataclasses import asdict, dataclass
from itertools import pairwise
import json
import math
from pathlib import Path
import random

from .functional_scenarios import BODY_RADIUS, ROOT, Layout, Motion, Vec, Volume, interval, render_world

CATALOG = ROOT / "scenarios/functional_catalog_v2.json"


@dataclass(frozen=True, slots=True)
class SceneSpec:
    layout: Layout
    stratum: str
    route: tuple[Vec, ...]
    projected_duration_s: float
    rejection_reasons: tuple[str, ...]
    unavoidable_at_start: bool = False


@dataclass(frozen=True, slots=True)
class ThreatGeometry:
    identifier: str
    category: str
    geometry_type: str
    relative_position_m: Vec
    relative_velocity_m_s: Vec
    half_extent_m: Vec


def catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def threats(layout: Layout, origin: Vec, stamp_ns: int, *, observer_velocity_m_s: Vec = (0.0, 0.0, 0.0)):
    """D3 (advisor-unconfirmed). Geometry metadata uses one slot per volume."""
    values = [(obj, "solid", (0.0, 0.0, 0.0)) for obj in layout.solids]
    values.extend((obj, "restricted_zone", (0.0, 0.0, 0.0)) for obj in layout.zones)
    if layout.motion:
        motion = layout.motion
        now_s = stamp_ns / 1e9
        speed = motion.velocity if motion.delay_s <= now_s < motion.delay_s + motion.duration_s else (0.0, 0.0, 0.0)
        values.append((motion.at(stamp_ns), "moving_solid", speed))
    return tuple(ThreatGeometry(obj.identifier, category, obj.shape,
                                tuple(a-b for a,b in zip(obj.center,origin,strict=True)),
                                tuple(a-b for a,b in zip(speed,observer_velocity_m_s,strict=True))
                                if category != "restricted_zone" else (0.0, 0.0, 0.0), obj.half)
                 for obj,category,speed in values)


def _point(a, b, fraction):
    return tuple(x+(y-x)*fraction for x,y in zip(a,b,strict=True))


def _bearing_y(start, goal, x):
    return _point(start,goal,(x-start[0])/(goal[0]-start[0]))[1]


def _candidate(entry, shared, split, seed, rng):
    def draw(key):
        return round(rng.uniform(*entry["ranges"][key]), 4)

    def common(key):
        return round(rng.uniform(*shared[key]), 4)

    sign = rng.choice((-1, 1))
    # D1 (advisor-unconfirmed). Fixed-count strata aid calibration, with seeded variation within them.
    challenge = seed % 10 < entry["challenge_per_10"]
    start = common("start_x"), common("start_y"), shared["start_z_m"]
    offset = sign*draw("bearing_offset") if entry["solid"] == "passage" else common("goal_y_offset")
    goal = common("goal_x"), round(start[1]+offset,4), shared["goal_z_m"]
    solids, zones = [], []
    motion = None
    x = draw("x")
    aim_y = _bearing_y(start,goal,x)
    if entry["solid"] == "passage":
        pad = draw("width")/2
        gap = aim_y+(sign*draw("challenge_offset") if challenge else rng.uniform(-0.10,0.10))
        depth = draw("wall_half_depth")
        for name, low, high in (("wall_lower",-3.9,gap-pad),("wall_upper",gap+pad,3.9)):
            solids.append(Volume(name,"box",(x,(low+high)/2,0.65),(depth,(high-low)/2,0.65)))
    if entry["solid"] == "single":
        mixed = entry["zones"] == "mixed"
        solid_x = draw("static_x") if mixed else x
        side = rng.choice(("static","moving","zone")) if mixed else "static"
        blocking = challenge and side == "static"
        offset_y = (0.0 if mixed else draw("challenge_y")) if blocking else sign*draw("clear_y")
        half = draw("static_half" if mixed else "half_size")
        solids.append(Volume("static_obstacle",rng.choice(("box","cylinder")),
                             (solid_x,_bearing_y(start,goal,solid_x)+offset_y,0.65),(half,half,0.65)))
    if entry["motion"] == "encounter":
        speed = draw("speed")
        initial_y = aim_y+(draw("challenge_y") if challenge else sign*draw("clear_y"))
        motion = Motion(Volume("moving_box","box",(x,initial_y,0.50),(0.26,0.26,0.35)),
                        (-speed,speed*draw("approach_slope"),0.0),7.0,12.5)
    if entry["motion"] == "crossing":
        speed, origin_offset = draw("speed"), draw("start_offset")
        nominal = shared["hover_stamp_s"] + math.dist(start,(x,aim_y,start[2])) / shared["steady_speed_m_s"]
        nominal += shared["response_delay_s"] + shared["response_tau_s"]
        hit = challenge and (entry["zones"] != "mixed" or side == "moving")
        time_offset = draw("conflict_jitter_s") if hit else draw("clear_delay_s")
        motion = Motion(Volume("moving_box","box",(x,aim_y-sign*origin_offset,0.50),(0.27,0.27,0.35)),
                        (0.0,sign*speed,0.0),nominal+time_offset-origin_offset/speed,2*origin_offset/speed)
    if entry["zones"] == "mixed":
        zone_x = draw("zone_x")
        half = draw("zone_half")
        zone_y = _bearing_y(start,goal,zone_x)+(0.0 if challenge and side == "zone" else sign*draw("clear_y"))
        zones.append(Volume("restricted_zone","cylinder",(zone_x,zone_y,0.65),(half,half,0.65)))
    if entry["zones"] == "supplementary":
        half = draw("zone_half")
        zone_y = aim_y+(0.0 if challenge else sign*draw("clear_y"))
        zones.append(Volume("restricted_zone","cylinder",(x,zone_y,0.65),(half,half,0.65)))
        if rng.random() < 0.55:
            zones.append(Volume("zone_secondary","box",(1.25,aim_y+sign*1.85,0.65),(0.33,0.33,0.65)))
        if entry["solid"] == "optional" and rng.random() < 0.35:
            solids.append(Volume("supplementary_solid","box",(-1.45,aim_y+sign*1.75,0.65),(0.31,0.31,0.65)))
    return Layout(entry["id"],split,seed,start,goal,tuple(solids),tuple(zones),motion), ("conflict" if challenge else "clear")


def _route_candidates(layout: Layout):
    start, goal = layout.start, layout.goal
    z = start[2]
    yield start,goal
    passage = {o.identifier:o for o in layout.solids}
    if "wall_lower" in passage and "wall_upper" in passage:
        lower, upper = passage["wall_lower"], passage["wall_upper"]
        x = lower.center[0]
        y = (lower.center[1]+lower.half[1]+upper.center[1]-upper.half[1])/2
        for extension in (1.0,1.3,1.7,2.0):
            yield start,(x-extension,y,z),(x+extension,y,z),goal
        return
    for y in (-2.85,-2.35,-1.85,-1.4,-0.95,0.95,1.4,1.85,2.35,2.85):
        for lead in (0.85,1.25,1.65):
            yield start,(start[0]+lead,y,z),(goal[0]-lead,y,z),goal


def _static_clear(layout, route, radius):
    if not all(all(lo+m <= x <= hi-m for lo,hi,x,m in
                   zip(layout.lower,layout.upper,point,(radius,radius,BODY_RADIUS),strict=True))
               for point in route):
        return False
    return all(interval(obj,a,b,radius) is None
               for a,b in pairwise(route) for obj in (*layout.solids,*layout.zones))


def _schedule(route, shared, *, direct=False):
    time = shared["hover_stamp_s"]
    speed = shared["steady_speed_m_s"] if direct else shared["survey_speed_m_s"]
    for i,(a,b) in enumerate(pairwise(route)):
        wait = shared["response_delay_s"] + shared["response_tau_s"] if i == 0 else 0.70
        yield a,a,time,time+wait
        time += wait
        end = time+math.dist(a,b)/speed
        yield a,b,time,end
        time = end


def _motion_conflict(motion, schedule, margin, uncertainty=0.0):
    if motion is None:
        return None
    # Inflate along the mover axes to cover a timing band around each prescribed pose.
    inflation = tuple(abs(v)*uncertainty for v in motion.velocity)
    obj = motion.volume
    relative_volume = Volume(obj.identifier,obj.shape,(0.,0.,0.),
                             tuple(a+b for a,b in zip(obj.half,inflation,strict=True)))
    for a,b,t0,t1 in schedule:
        switches = (motion.delay_s,motion.delay_s+motion.duration_s)
        cuts = sorted([t0,t1]+[x for x in switches if t0 < x < t1])
        for begin,end in pairwise(cuts):
            positions = [_point(a,b,(t-t0)/(t1-t0)) for t in (begin,end)]
            centers = [motion.at(round(t*1e9)).center for t in (begin,end)]
            relative = [tuple(x-y for x,y in zip(p,c,strict=True)) for p,c in zip(positions,centers,strict=True)]
            hit = interval(relative_volume,*relative,margin)
            if hit is not None:
                stamp = begin+(end-begin)*hit[0]
                rp = _point(*relative,hit[0])
                rv = tuple((y-x)/(end-begin) for x,y in zip(*relative,strict=True))
                distance = math.hypot(*rp[:2])
                closing_speed = max(0.0,-sum(x*y for x,y in zip(rp[:2],rv[:2],strict=True))/distance) if distance else None
                return stamp,closing_speed
    return None


def _time_budget(layout, shared, radius):
    conflict = _motion_conflict(layout.motion,_schedule((layout.start,layout.goal),shared,direct=True),radius)
    if conflict is None:
        return None
    t = max(0.0,conflict[0]-shared["hover_stamp_s"]-shared["response_delay_s"])
    tau = shared["response_tau_s"]
    lateral = shared["steady_speed_m_s"]*(t-tau*(-math.expm1(-t/tau)))
    obstacle = layout.motion.at(round(conflict[0]*1e9))
    x = min(layout.goal[0],max(layout.start[0],obstacle.center[0]))
    gap = radius+obstacle.half[1]-abs(_bearing_y(layout.start,layout.goal,x)-obstacle.center[1])
    return max(0.0,gap),lateral


def unavoidable_at_start(layout, shared):
    start = layout.start
    if not _static_clear(layout,(start,start),BODY_RADIUS):
        return True
    stamp = shared["hover_stamp_s"]
    return _motion_conflict(layout.motion,[(start,start,stamp,stamp+shared["response_delay_s"])],BODY_RADIUS) is not None


def _certificate(layout, shared):
    radius = BODY_RADIUS+shared["placement_margin_m"]
    if unavoidable_at_start(layout,shared):
        return None,"unavoidable_at_start"
    budget = _time_budget(layout,shared,radius)
    if budget is not None and budget[0] > budget[1]:
        return None,"insufficient_modeled_lateral_budget"
    if layout.motion:
        motion = layout.motion
        for obj in (motion.volume,motion.at(round((motion.delay_s+motion.duration_s)*1e9))):
            if any(c-h < lo or c+h > hi for c,h,lo,hi in zip(obj.center,obj.half,layout.lower,layout.upper,strict=True)):
                return None,"moving_geometry_out_of_bounds"
    routes = sorted(_route_candidates(layout),key=lambda route:sum(math.dist(a,b) for a,b in pairwise(route)))
    static_possible = False
    for route in routes:
        if not _static_clear(layout,route,radius):
            continue
        static_possible = True
        schedule = list(_schedule(route,shared))
        duration = schedule[-1][3]-shared["hover_stamp_s"]
        if duration > layout.timeout_s-2.0:
            continue
        if _motion_conflict(layout.motion,schedule,radius,shared["arrival_uncertainty_s"]) is None:
            return (route,duration),None
    return None,("no_timed_witness" if static_possible else "no_static_witness")


def generate(family, split, seed, *, allow_test=False, profile="main"):
    if split == "test" and not allow_test:
        raise PermissionError("Sealed test specs require explicit allow_test=True")
    data = catalog()
    if profile != "main" or not data["profiles"][profile]["enabled"]:
        raise ValueError("Only the main profile is enabled; robustness is reserved")
    limits = data["seed_ranges"].get(split)
    entry = next((row for row in data["families"] if row["id"] == family),None)
    if limits is None or entry is None or type(seed) is not int or not limits[0] <= seed <= limits[1]:
        raise ValueError("Unknown family or split, or seed outside its assigned range")
    rng = random.Random(f"v2/{family}/{split}/{seed}")
    rejections = []
    for _ in range(100):
        layout,stratum = _candidate(entry,data["shared"],split,seed,rng)
        if len(threats(layout,layout.start,0)) > data["shared"]["max_threats"]:
            raise ValueError(f"Too many simulation threats in {family}")
        proof,reason = _certificate(layout,data["shared"])
        if proof is not None:
            return SceneSpec(layout,stratum,*proof,tuple(rejections))
        rejections.append(reason)
    raise ValueError(f"No certified candidate for {family}/{split}/{seed}: {rejections}")


def descriptors(spec):
    if spec.layout.split == "test":
        raise PermissionError("The sealed test pool does not expose difficulty descriptors")
    layout = spec.layout
    shared = catalog()["shared"]
    radius = BODY_RADIUS+shared["placement_margin_m"]
    arena = (layout.upper[0]-layout.lower[0])*(layout.upper[1]-layout.lower[1])
    def footprint(obj):
        return 4*obj.half[0]*obj.half[1] if obj.shape == "box" else math.pi*obj.half[0]**2
    conflict = _motion_conflict(layout.motion,_schedule((layout.start,layout.goal),shared,direct=True),radius)
    def free_radius(point):
        static = [obj.clearance(point) for obj in (*layout.solids,*layout.zones)]
        edges = [gap for j in (0,1) for gap in (point[j]-layout.lower[j],layout.upper[j]-point[j])]
        return min(static+edges)
    candidates = sorted(_route_candidates(layout),key=lambda route:sum(math.dist(a,b) for a,b in pairwise(route)))
    static_route = next(route for route in candidates if _static_clear(layout,route,radius))
    samples = []
    for a,b in pairwise(static_route):
        n = max(1,math.ceil(math.dist(a,b)/0.1))
        samples.extend(_point(a,b,i/n) for i in range(n+1))
    gap = None
    if len(layout.solids)==2 and layout.solids[0].identifier=="wall_lower":
        a,b = layout.solids
        gap = b.center[1]-b.half[1]-a.center[1]-a.half[1]
    return {
        "direct_static_intersection": not _static_clear(layout,(layout.start,layout.goal),radius),
        "static_path_bottleneck_diameter_m": 2*min(map(free_radius,samples)),
        "passage_gap_m": gap,
        "solid_footprint_fraction": sum(map(footprint,layout.solids))/arena,
        "moving_footprint_fraction": footprint(layout.motion.volume)/arena if layout.motion else 0.0,
        "zone_footprint_fraction": sum(map(footprint,layout.zones))/arena,
        "time_to_conflict_s": conflict[0]-shared["hover_stamp_s"] if conflict else None,
        "closing_speed_m_s": conflict[1] if conflict else None,
    }


def canonical(spec):
    return json.dumps(asdict(spec),sort_keys=True,separators=(",",":"),allow_nan=False).encode()+b"\n"


def materialize(spec, *, plugin, ledger, allow_test=False):
    document = render_world(spec.layout,plugin=plugin,ledger=ledger,allow_test=allow_test)
    return document.replace(b"Task 13.6 functional copy.",b"Task 13.7 functional v2 copy.",1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family")
    parser.add_argument("split",choices=("train","validation","test"))
    parser.add_argument("seed",type=int)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--plugin",type=Path,required=True)
    parser.add_argument("--allow-test",action="store_true")
    args = parser.parse_args()
    spec = generate(args.family,args.split,args.seed,allow_test=args.allow_test)
    root = args.output_dir.resolve()
    document = materialize(spec,plugin=args.plugin.resolve(),ledger=root/"ticks.tsv",allow_test=args.allow_test)
    root.mkdir()
    (root/"functional.sdf").write_bytes(document)
    (root/"layout.json").write_bytes(canonical(spec))


if __name__ == "__main__":
    main()
