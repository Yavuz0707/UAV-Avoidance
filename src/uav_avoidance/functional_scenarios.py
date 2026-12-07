"""Deterministic, offline functional scene specs and disposable Gazebo copies."""

import argparse
from collections import deque
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import random
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
STOCK = Path("/usr/share/gz/gz-sim8/worlds/multicopter_velocity_control.sdf")
STOCK_SHA = "836751d49d0049171586c5dbc58a18ad7a37ef8a475de9a796b5b1ff8168547b"
X3 = ROOT / "assets/drones/x3_uav/model.sdf"
CATALOG = ROOT / "scenarios/functional_catalog.json"
BODY_RADIUS = 0.37
SAFETY_MARGIN = 0.15
Vec = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Volume:
    identifier: str
    shape: str
    center: Vec
    half: Vec

    def clearance(self, point: Vec, margin=0.0):
        dx, dy, dz = (abs(v-c) for v, c in zip(point, self.center, strict=True))
        a, b, h = (size + margin for size in self.half)
        sides = (dx-a, dy-b, dz-h) if self.shape == "box" else (math.hypot(dx, dy)-a, dz-h)
        return math.hypot(*(max(0, v) for v in sides)) + min(max(sides), 0)


@dataclass(frozen=True, slots=True)
class Motion:
    volume: Volume
    velocity: Vec
    delay_s: float
    duration_s: float

    def at(self, time_ns: int):
        elapsed = min(self.duration_s, max(0.0, time_ns / 1e9 - self.delay_s))
        return Volume(self.volume.identifier, self.volume.shape,
                      tuple(c+v*elapsed for c,v in zip(self.volume.center, self.velocity, strict=True)),
                      self.volume.half)


@dataclass(frozen=True, slots=True)
class Layout:
    family: str
    split: str
    seed: int
    start: Vec
    goal: Vec
    solids: tuple[Volume, ...] = ()
    zones: tuple[Volume, ...] = ()
    motion: Motion | None = None
    lower: Vec = (-5.75, -3.9, 0.0)
    upper: Vec = (5.75, 3.9, 3.0)
    goal_radius: float = 0.30
    timeout_s: float = 30.0
    rejected_candidates: int = 0


def interval(volume: Volume, a: Vec, b: Vec, margin=0.0):
    """Closed segment interval in a box or vertical cylinder, expanded by a margin."""
    u = [p-c for p,c in zip(a, volume.center, strict=True)]
    d = [q-p for p,q in zip(a,b,strict=True)]
    half = [v+margin for v in volume.half]
    lo, hi = 0.0, 1.0
    if volume.shape == "cylinder":
        aa = d[0]**2+d[1]**2
        bb = 2*(u[0]*d[0]+u[1]*d[1])
        cc = u[0]**2+u[1]**2-half[0]**2
        if aa:
            discriminant = bb**2-4*aa*cc
            if discriminant < 0:
                return None
            root = math.sqrt(discriminant)
            lo, hi = max(lo,(-bb-root)/(2*aa)), min(hi,(-bb+root)/(2*aa))
        elif cc > 0:
            return None
    for i in (range(3) if volume.shape == "box" else (2,)):
        if d[i] == 0:
            if abs(u[i]) > half[i]:
                return None
        else:
            low, high = sorted(((-half[i]-u[i])/d[i], (half[i]-u[i])/d[i]))
            lo, hi = max(lo, low), min(hi, high)
    return (lo, hi) if lo <= hi else None


def feasible(layout: Layout):
    """Certify a fixed-altitude static path only; moving obstacles are excluded."""
    margin = BODY_RADIUS+SAFETY_MARGIN
    z = layout.start[2]
    volumes = (*layout.solids, *layout.zones)
    spacing = 0.25

    def in_bounds(point):
        return all(l+m <= p <= h-m for p,l,h,m in zip(
            point, layout.lower, layout.upper, (margin, margin, BODY_RADIUS), strict=True))

    def clear(a, b):
        return all(interval(obj, a, b, margin) is None for obj in volumes)

    if not in_bounds(layout.start) or not in_bounds(layout.goal):
        return False
    if clear(layout.start, layout.goal):
        return True
    start = (round(layout.start[0]/spacing), round(layout.start[1]/spacing))
    first = (spacing*start[0], spacing*start[1], z)
    if not in_bounds(first) or not clear(layout.start,first):
        return False
    queue, seen = deque([start]), {start}
    while queue:
        x,y = queue.popleft()
        point = (x*spacing,y*spacing,z)
        if abs(point[0]-layout.goal[0]) <= spacing and abs(point[1]-layout.goal[1]) <= spacing and clear(point,layout.goal):
            return True
        for i,j in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            dest = (i*spacing,j*spacing,z)
            if (i,j) not in seen and in_bounds(dest) and clear(point,dest):
                queue.append((i,j))
                seen.add((i,j))
    return False


def catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def generate(family: str, split: str, seed: int, *, allow_test=False):
    if split == "test" and not allow_test:
        raise PermissionError("Sealed test specs require explicit allow_test=True")
    data = catalog()
    limits = data["seed_ranges"].get(split)
    definition = next((entry for entry in data["families"] if entry["id"]==family), None)
    if limits is None or definition is None or type(seed) is not int or not limits[0] <= seed <= limits[1]:
        raise ValueError("Unknown family or split, or seed outside its assigned range")
    rng = random.Random(f"{family}/{split}/{seed}")
    for attempt in range(100):
        y = round(rng.uniform(-0.35, 0.35), 4)
        start = (round(rng.uniform(-4.4,-3.8),4),y,0.45)
        goal = (round(rng.uniform(3.5,4.3),4),y,0.45)
        solids = tuple(
            Volume(f"solid_{shape}_{i}", "cylinder" if shape=="cylinder" else "box",
                   (round(-2+i*1.6+rng.uniform(-0.3,0.3),4), round(y+(-1)**i*rng.uniform(1.25,2.45),4), 0.68),
                   (0.36,0.36,0.68) if shape=="cylinder" else ((0.19,0.63,0.68) if shape=="wall" else (0.42,0.43,0.68)))
            for i,shape in enumerate(definition["static_shapes"])
        )
        zones = tuple(
            Volume(f"zone_{shape}_{i}",shape,
                   (round(-0.95+2*i+rng.uniform(-0.35,0.35),4),round(y-(-1)**i*rng.uniform(1.35,2.15),4),0.70),
                   (0.45,0.45,0.70) if shape=="cylinder" else (0.60,0.53,0.70))
            for i,shape in enumerate(definition["zone_shapes"])
        )
        motion = None
        if definition["motion"] == "oncoming":
            motion = Motion(Volume("moving_box","box",(round(rng.uniform(2.1,2.8),4),y,0.50),(0.28,0.28,0.35)),
                            (round(rng.uniform(-0.48,-0.37),4),0.0,0.0),5.0,12.0)
        elif definition["motion"] == "crossing":
            motion = Motion(Volume("moving_box","box",(round(rng.uniform(-0.3,1.1),4),y-2.20,0.50),(0.29,0.29,0.35)),
                            (0.0,round(rng.uniform(0.60,0.75),4),0.0),0.60,7.0)
        layout = Layout(family,split,seed,start,goal,solids,zones,motion,rejected_candidates=attempt)
        if motion and any(not (
                layout.lower[axis] <= motion.at(t).center[axis]-motion.volume.half[axis]
                and motion.at(t).center[axis]+motion.volume.half[axis] <= layout.upper[axis]
                for axis in (0, 1)) for t in (0, 30_000_000_000)):
            continue
        if feasible(layout):
            return layout
    raise ValueError(f"No feasible static layout found for {family}/{split}/{seed}")


def canonical(layout: Layout):
    return json.dumps(asdict(layout), sort_keys=True, separators=(",",":"), allow_nan=False).encode() + b"\n"


def _geometry(parent, volume):
    geometry = ET.SubElement(parent,"geometry")
    primitive = ET.SubElement(geometry,volume.shape)
    if volume.shape=="box":
        ET.SubElement(primitive,"size").text = " ".join(str(2*x) for x in volume.half)
    else:
        ET.SubElement(primitive,"radius").text = str(volume.half[0])
        ET.SubElement(primitive,"length").text = str(2*volume.half[2])


def _solid(world, volume, *, physical=True, color=None, translucent=True):
    model=ET.SubElement(world,"model",name=volume.identifier)
    ET.SubElement(model,"static").text="true"
    ET.SubElement(model,"pose").text=" ".join(map(str,volume.center))+" 0 0 0"
    link=ET.SubElement(model,"link",name="body")
    if physical:
        _geometry(ET.SubElement(link,"collision",name="collision"),volume)
    visual=ET.SubElement(link,"visual",name="shape")
    _geometry(visual,volume)
    if not physical and translucent:
        ET.SubElement(visual,"transparency").text="0.60"
    default_color = "0.1 0.50 0.45 1" if physical else "0.9 0.08 0.08 1"
    ET.SubElement(ET.SubElement(visual,"material"),"diffuse").text=color or default_color


def render_world(layout: Layout, *, plugin: Path, ledger: Path, allow_test=False):
    if layout.split == "test" and not allow_test:
        raise PermissionError("Sealed test worlds are unavailable to default materialization")
    source = STOCK.read_bytes()
    if sha256(source).hexdigest() != STOCK_SHA:
        raise ValueError("Expected stock 8.15.0 velocity-control example")
    document = ET.fromstring(source)
    world = document.find("world")
    world.set("name","functional_x3")
    world.find("physics/real_time_factor").text="0"
    for item in list(world.findall("plugin")):
        name=item.get("filename")
        if name in ("gz-sim-sensors-system","gz-sim-user-commands-system"):
            world.remove(item)
        elif name=="gz-sim-physics-system":
            ET.SubElement(ET.SubElement(item,"contacts"),"include_entity_names").text="true"
    stock_x3 = next(item for item in world.findall("include") if "X3 UAV/4" in item.findtext("uri"))
    for item in world.findall("include"):
        world.remove(item)
    drone=ET.parse(X3).find("model")
    drone.find("pose").text = f"{layout.start[0]} {layout.start[1]} 0.075 0 0 0"
    for item in stock_x3.findall("plugin"):
        if item.get("filename") != "gz-sim-odometry-publisher-system":
            drone.append(item)
    for index,link in enumerate(drone.findall("link")):
        collision=link.find("collision")
        if collision is None:
            continue
        sensor=ET.SubElement(link,"sensor",name=f"functional_contact_{index}",type="contact")
        config=ET.SubElement(sensor,"contact")
        ET.SubElement(config,"collision").text=collision.get("name")
        ET.SubElement(config,"topic").text=f"/functional_x3/contact/{index}"
    world.append(drone)
    ET.SubElement(world,"plugin",filename="gz-sim-contact-system",name="gz::sim::systems::Contact")
    for volume in layout.solids:
        _solid(world,volume)
    for zone in layout.zones:
        _solid(world,zone,physical=False)
    if layout.motion:
        _solid(world,layout.motion.volume)
    _solid(world, Volume("start_marker","cylinder",(*layout.start[:2],.009),(.28,.28,.009)),
           physical=False,color="0.07 0.56 0.91 1",translucent=False)
    _solid(world, Volume("destination_marker","box",(*layout.goal[:2],.009),(.28,.28,.009)),
           physical=False,color="0.96 0.59 0.06 1",translucent=False)
    probe=ET.SubElement(world,"plugin",filename=str(plugin),name="uav_avoidance::FunctionalLedger")
    ET.SubElement(probe,"path").text=str(ledger)
    if layout.motion:
        for tag,value in (
            ("motion",layout.motion.volume.identifier), ("origin"," ".join(map(str,layout.motion.volume.center))),
            ("velocity"," ".join(map(str,layout.motion.velocity))), ("delay",str(layout.motion.delay_s)),
            ("duration",str(layout.motion.duration_s)),
        ):
            ET.SubElement(probe,tag).text=value
    ET.indent(document)
    return b'<?xml version="1.0"?>\n<!-- Task 13.6 functional copy. -->\n'+ET.tostring(document,encoding="utf-8")+b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family")
    parser.add_argument("split", choices=("train", "validation", "test"))
    parser.add_argument("seed", type=int)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--plugin", type=Path, required=True)
    parser.add_argument("--allow-test", action="store_true", help="Explicitly materialize a sealed test layout")
    args = parser.parse_args()
    layout = generate(args.family, args.split, args.seed, allow_test=args.allow_test)
    output_dir = args.output_dir.resolve()
    world = render_world(layout, plugin=args.plugin.resolve(), ledger=output_dir/"ticks.tsv",
                         allow_test=args.allow_test)
    output_dir.mkdir()
    (output_dir/"functional.sdf").write_bytes(world)
    (output_dir/"layout.json").write_bytes(canonical(layout))


if __name__ == "__main__":
    main()
