"""Observation-only artificial potential field for civilian Gazebo benchmarks."""

from dataclasses import dataclass, field, fields
from math import hypot, isfinite
from operator import index

import numpy as np


@dataclass(frozen=True, slots=True)
class APFConfig:
    """Policy coefficients with finite allowed ranges in field metadata."""

    # The units of the gains follow the corresponding SI measurements.
    attraction_gain: float = field(default=.8, metadata={"range": (0., 3.)})
    attraction_limit: float = field(default=.8, metadata={"range": (0., 1.)})
    velocity_damping: float = field(default=.35, metadata={"range": (0., 2.)})
    repulsion_gain: float = field(default=1., metadata={"range": (0., 3.)})
    influence_m: float = field(default=.8, metadata={"range": (.1, 2.)})
    closing_lookahead_s: float = field(default=.7, metadata={"range": (0., 2.)})
    closing_cap_m: float = field(default=.45, metadata={"range": (0., 1.)})
    zone_multiplier: float = field(default=1.2, metadata={"range": (1., 3.)})
    altitude_gain: float = field(default=.65, metadata={"range": (0., 3.)})
    altitude_band_m: float = field(default=.17, metadata={"range": (.02, .5)})
    gap_gain: float = field(default=.85, metadata={"range": (0., 3.)})
    gap_lookahead_m: float = field(default=3., metadata={"range": (.25, 5.)})
    escape_gain: float = field(default=.18, metadata={"range": (0., .6)})
    stagnation_threshold: float = field(default=.12, metadata={"range": (0., .5)})
    escape_mode: str = "off"

    def __post_init__(self):
        if self.escape_mode not in ("off", "tangent", "seeded"):
            raise ValueError("escape_mode must be off, tangent or seeded")
        for item in fields(self):
            if "range" in item.metadata:
                low, high = item.metadata["range"]
                value = getattr(self, item.name)
                if not isfinite(value) or not low <= value <= high:
                    raise ValueError(f"{item.name} must be finite and in [{low}, {high}]")


# Public, frozen environment constants. No scene object is passed to this policy.
BODY_RADIUS_M = .37
BASE_MARGIN_M = .15
LOWER_CENTER_M = .37
UPPER_CENTER_M = 2.63
GOAL_RADIUS_M = .30
_EPS = 1e-12


def _positive_ramp(distance, width):
    return min(1., max(0., 1. - distance/width))


def _repulsion(obs, config):
    force = np.zeros(3, dtype=np.float64)
    primary = None
    highest = 0.
    for slot, record in enumerate(obs[9:36].reshape(3, 9)):
        if record[8] == 0:
            continue
        offset, velocity = record[:3], record[3:6]
        distance = hypot(*offset)
        if distance <= _EPS:
            # A zero offset has no measured surface direction.
            continue
        direction = offset/distance
        closing_speed = max(0., -float(np.dot(velocity, direction)))
        # The CPA clearance already includes the fixed body and margin padding.
        predicts_near = 0. < record[6] <= 10. and record[7] <= config.influence_m
        expansion = min(config.closing_cap_m, config.closing_lookahead_s*closing_speed) if predicts_near else 0.
        clearance = distance - (BODY_RADIUS_M + BASE_MARGIN_M + expansion)
        strength = config.repulsion_gain * _positive_ramp(clearance, config.influence_m)
        if obs[36+slot] > 0:
            strength *= config.zone_multiplier
        force -= strength*direction
        if strength > highest:
            primary, highest = direction, strength
    return force, primary


def _gap_pull(goal_x, dx, dy, width, config):
    if width <= 0. or dx*goal_x < 0. or abs(dx) > abs(goal_x):
        return 0.
    usable_half_width = max(.05, width/2 - BODY_RADIUS_M - BASE_MARGIN_M)
    lateral = float(np.clip(dy/usable_half_width, -1., 1.))
    return config.gap_gain*lateral*_positive_ramp(abs(dx), config.gap_lookahead_m)


class APFPolicy:
    """Convert one raw 42-value observation into the shared normalized action."""

    def __init__(self, config=None):
        self.config = APFConfig() if config is None else config

    def action(self, observation, *, episode_seed=0):
        obs = np.asarray(observation, dtype=np.float64)
        if obs.shape != (42,) or not np.isfinite(obs).all():
            raise ValueError("Expected one finite 42-value observation v2")
        config = self.config
        goal = obs[:3]
        distance = hypot(*goal)
        attraction = goal * min(config.attraction_gain, config.attraction_limit/max(distance, _EPS))
        repulsion, primary = _repulsion(obs, config)
        result = attraction + repulsion - config.velocity_damping*obs[3:6]
        altitude = obs[6]
        result[2] += config.altitude_gain * (
            _positive_ramp(altitude-LOWER_CENTER_M, config.altitude_band_m)
            - _positive_ramp(UPPER_CENTER_M-altitude, config.altitude_band_m))
        result[1] += _gap_pull(goal[0], *obs[39:42], config)

        if (config.escape_mode != "off" and primary is not None and hypot(*goal[:2]) > GOAL_RADIUS_M
                and hypot(*result[:2]) < config.stagnation_threshold):
            if config.escape_mode == "tangent":
                direction = np.array([-primary[1], primary[0]])
                scale = hypot(*direction)
                if scale > _EPS:
                    direction /= scale
                    if np.dot(direction, goal[:2]) < 0.:
                        direction *= -1.
            else:
                rng = np.random.default_rng(index(episode_seed))
                angle = rng.uniform(-np.pi, np.pi)
                direction = np.array([np.cos(angle), np.sin(angle)])
            result[:2] += config.escape_gain*direction
        # UAVAvoidanceEnv.step applies its optional action_filter hook and the
        # shared slew, vertical scaling and body-frame conversion after this.
        return np.clip(result, -1., 1.).astype(np.float32)
