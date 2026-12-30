"""Fixed descriptive OOD fixtures, kept outside the generated layout splits."""

from dataclasses import dataclass
from functools import lru_cache
import json
import math
import random

from .environment_contract import passage_features
from .functional_scenarios import BODY_RADIUS, ROOT, Layout, Motion, Volume
from .functional_scenarios_v2 import SceneSpec, threats

CATALOG = ROOT / "scenarios/ood_catalog_v1.json"
SCOPE = "out-of-distribution, descriptive, not part of the sealed test"


@dataclass(frozen=True, slots=True)
class OODLayout(Layout):
    passage_pairs: tuple[tuple[str, str], ...] = ()


@lru_cache(maxsize=1)
def catalog():
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    ids = [item["id"] for item in data["maps"]]
    if (data["schema_version"] != 1 or data["scope"] != SCOPE
            or (data["environment"], data["observation"], data["nominal_altitude_m"]) != ("v3", "v2", .55)
            or len(ids) != 5 or len(set(ids)) != 5 or data["variations_per_map"] != 20
            or data["seed_base"] != 400000 or data["map_seed_stride"] < 20):
        raise ValueError("Unexpected registered OOD catalog")
    return data


def cases():
    data = catalog()
    return tuple((row["id"], data["seed_base"] + index * data["map_seed_stride"] + variation)
                 for index, row in enumerate(data["maps"])
                 for variation in range(data["variations_per_map"]))


def _volume(row):
    obj = Volume(row["id"], row["shape"], tuple(row["center"]), tuple(row["half"]))
    if (obj.shape not in {"box", "cylinder"} or len(obj.center) != 3 or len(obj.half) != 3
            or not all(map(math.isfinite, obj.center + obj.half)) or min(obj.half) <= 0.0
            or (obj.shape == "cylinder" and obj.half[0] != obj.half[1])):
        raise ValueError(f"Invalid OOD volume {obj.identifier}")
    return obj


def scene(map_id, seed):
    if type(seed) is not int or (map_id, seed) not in cases():
        raise ValueError("Expected a seed registered for this OOD map")
    data = catalog()
    item = next(row for row in data["maps"] if row["id"] == map_id)
    rng = random.Random(f"ood-v1/{map_id}/{seed}")
    altitude = data["nominal_altitude_m"]

    def endpoint(xy):
        return tuple(round(v + rng.uniform(-j, j), 4)
                     for v, j in zip(xy, data["endpoint_xy_jitter_m"], strict=True)) + (altitude,)

    motion = item.get("motion")
    if motion:
        motion = Motion(_volume(motion["volume"]), tuple(motion["velocity"]),
                        motion["delay_s"], motion["duration_s"])
    layout = OODLayout(map_id, "ood", seed, endpoint(item["start_xy"]), endpoint(item["goal_xy"]),
                       tuple(_volume(row) for row in item.get("solids", ())),
                       tuple(_volume(row) for row in item.get("zones", ())), motion,
                       passage_pairs=tuple(map(tuple, item.get("passage_pairs", ()))))
    records = threats(layout, layout.start, 0)
    if not 1 <= len(records) == item["threat_count"] <= 3:
        raise ValueError(f"Unexpected OOD threat count in {map_id}")
    objects = (*layout.solids, *layout.zones)
    if motion:
        objects += (motion.volume, motion.at(round((motion.delay_s + motion.duration_s) * 1e9)))
    if len({item.identifier for item in records}) != len(records):
        raise ValueError("OOD threat identifiers must be unique")
    def inside(center, half):
        return all(lo - 1e-10 <= x-r and x+r <= hi + 1e-10 for lo, hi, x, r in
                   zip(layout.lower, layout.upper, center, half, strict=True))

    if not all(inside(obj.center, obj.half) for obj in objects):
        raise ValueError(f"OOD threat geometry is outside the common arena in {map_id}")
    walls = {obj.identifier: obj for obj in layout.solids}
    last_plane = layout.start[0]
    for lower_id, outer_id in layout.passage_pairs:
        lower, outer = walls[lower_id], walls[outer_id]
        x = outer.center[0]
        if (lower.shape != "box" or outer.shape != "box"
                or x - outer.half[0] < lower.center[0] - lower.half[0]
                or x + outer.half[0] > lower.center[0] + lower.half[0]
                or not last_plane < x - outer.half[0] < x + outer.half[0] < layout.goal[0]
                or passage_features(layout, (x, 0., altitude))[2] <= 2 * BODY_RADIUS):
            raise ValueError(f"Invalid OOD passage geometry in {map_id}")
        last_plane = x + outer.half[0]
    route = (layout.start, *(tuple(xy) + (altitude,) for xy in item["oracle_waypoints_xy"]), layout.goal)
    if not all(inside(point, (BODY_RADIUS,) * 3) for point in route):
        raise ValueError(f"OOD witness waypoint is outside the common arena in {map_id}")
    return SceneSpec(layout, "descriptive-ood", route, sum(math.dist(a, b) for a, b in zip(route, route[1:])) / .43, ())
