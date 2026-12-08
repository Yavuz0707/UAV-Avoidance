"""Goal-relative measurements over linearly interpolated physics tick poses."""

from dataclasses import dataclass, field
from math import dist, sqrt


def segment_metrics(before, after, goal, radius):
    """Return closest distance and the fraction of the segment inside a sphere."""
    start = tuple(x - y for x, y in zip(before, goal, strict=True))
    delta = tuple(y - x for x, y in zip(before, after, strict=True))
    length_squared = sum(component * component for component in delta)
    if not length_squared:
        distance = dist(before, goal)
        return distance, float(distance <= radius)
    center = -sum(a * b for a, b in zip(start, delta, strict=True)) / length_squared
    closest = max(0.0, min(1.0, center))
    distance = sqrt(sum((a + closest * b) ** 2 for a, b in zip(start, delta, strict=True)))
    closest_line_squared = sum((a + center * b) ** 2 for a, b in zip(start, delta, strict=True))
    difference = radius * radius - closest_line_squared
    if difference <= 0.0:
        return distance, 0.0
    half_width = sqrt(difference / length_squared)
    overlap = min(1.0, center + half_width) - max(0.0, center - half_width)
    return distance, max(0.0, overlap)


@dataclass(slots=True)
class GoalDiagnostics:
    goal: tuple
    radius: float
    band_radius: float
    start: tuple
    start_ns: int
    end_ns: int = field(init=False)
    minimum_m: float = field(init=False)
    altitude_low_m: float = field(init=False)
    altitude_high_m: float = field(init=False)
    near_ns: float = 0.0
    inside_ns: float = 0.0
    position: tuple = field(init=False)

    def __post_init__(self):
        self.end_ns = self.start_ns
        self.minimum_m = dist(self.start, self.goal)
        self.altitude_low_m = self.altitude_high_m = self.start[2]
        self.position = self.start

    def consume(self, position, time_ns):
        duration = time_ns - self.end_ns
        closest, inside = segment_metrics(self.position, position, self.goal, self.radius)
        _, near = segment_metrics(self.position, position, self.goal, self.band_radius)
        self.minimum_m = min(self.minimum_m, closest)
        self.near_ns += duration * near
        self.inside_ns += duration * inside
        self.altitude_low_m = min(self.altitude_low_m, position[2])
        self.altitude_high_m = max(self.altitude_high_m, position[2])
        self.position = position
        self.end_ns = time_ns

    def snapshot(self):
        elapsed = self.end_ns - self.start_ns
        return {
            "elapsed_sim_ns": elapsed,
            "goal_distance_m": dist(self.position, self.goal),
            "minimum_goal_distance_m": self.minimum_m,
            "goal_radius_m": self.radius,
            "near_goal_radius_m": self.band_radius,
            "near_goal_s": self.near_ns / 1e9,
            "inside_goal_s": self.inside_ns / 1e9,
            "near_goal_fraction": self.near_ns / elapsed if elapsed else None,
            "inside_goal_fraction": self.inside_ns / elapsed if elapsed else None,
            "altitude_m": self.position[2],
            "minimum_altitude_m": self.altitude_low_m,
            "maximum_altitude_m": self.altitude_high_m,
        }
