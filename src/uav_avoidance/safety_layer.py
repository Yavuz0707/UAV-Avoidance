"""Experimental observation-only command filter for the frozen v2/v3 benchmark."""

from dataclasses import dataclass
from math import ceil, isfinite

import numpy as np

from .apf import BODY_RADIUS_M, LOWER_CENTER_M, UPPER_CENTER_M

DECISION_S = .10
DELAY_S = .22
TIME_CONSTANT_S = .40
STEADY_SPEED_M_S = np.array([.46, .46, .46*.25])


@dataclass(frozen=True, slots=True)
class SafetyConfig:
    horizon_s: float = 1.20
    margin_m: float = .09
    altitude_margin_m: float = .05

    def __post_init__(self):
        for name, low, high in (("horizon_s", .30, 2.), ("margin_m", 0., .25),
                                ("altitude_margin_m", 0., .15)):
            value = getattr(self, name)
            if not isfinite(value) or not low <= value <= high:
                raise ValueError(f"{name} must be finite and in [{low}, {high}]")


@dataclass(frozen=True, slots=True)
class FilterDecision:
    action: tuple[float, float, float]
    reason: str | None = None
    correction: str = "identity"
    fallback: bool = False

    @property
    def intervened(self):
        return self.reason is not None


def _alternatives(action, goal):
    yield "identity", action
    for scale in (.5, .25):
        yield "shrink", action*scale
    x, y, z = action
    for cosine, sine in ((2**-.5, 2**-.5), (0., 1.)):
        left = np.array((cosine*x-sine*y, sine*x+cosine*y, z))
        right = np.array((cosine*x+sine*y, -sine*x+cosine*y, z))
        turns = sorted((left, right), key=lambda turn: -float(turn[:2] @ goal[:2]))
        for turn in turns:
            yield "rotate", np.clip(turn, -1., 1.)
    for horizontal in (1., .5, 0.):
        for height in (1., -1.):
            yield "vertical", np.array((x*horizontal, y*horizontal, height))


def _segments_minimum(path):
    """Closest distance to zero anywhere along each linear path segment."""
    start = path[:, :-1]
    change = path[:, 1:] - start
    speed2 = np.sum(change*change, axis=-1, keepdims=True)
    along = np.clip(-np.sum(start*change, axis=-1, keepdims=True)/np.maximum(speed2, 1e-24), 0., 1.)
    return np.linalg.norm(start + along*change, axis=-1).min(axis=1)


def _blocked(minimum, start, end, margin):
    # Permit motion out of an already encroached margin when the prediction
    # never deepens it and ends farther out. No soft recovery inside the hard bound.
    recovering = (start > 0.) & (minimum >= start-1e-9) & (end > start+1e-6)
    return (minimum <= margin) & ~recovering


def _risks(obs, candidates, config):
    # Integrate velocity through a pure delay followed by a first-order response.
    # Frozen slew still applies afterwards. The previous command is unobserved.
    times = np.linspace(0., config.horizon_s, ceil(config.horizon_s/DECISION_S)+1)
    active = np.maximum(0., times-DELAY_S)
    response = active + TIME_CONSTANT_S*np.expm1(-active/TIME_CONSTANT_S)
    ego_v = obs[3:6]
    drift = ego_v*times[:, None]
    displacement = drift + (candidates[:, None, :]*STEADY_SPEED_M_S-ego_v)*response[:, None]
    height = obs[6]+displacement[..., 2]
    risks = {"lower_altitude": height-LOWER_CENTER_M, "upper_altitude": UPPER_CENTER_M-height}
    violations = [(reason, _blocked(clearance.min(axis=1), clearance[:, 0], clearance[:, -1],
                                    config.altitude_margin_m))
                  for reason, clearance in risks.items()]
    for slot, record in enumerate(obs[9:36].reshape(3, 9)):
        if not record[8]:
            continue
        surface_v = record[3:6]+ego_v
        label = ("zone" if obs[36+slot] else
                 "mover" if np.linalg.norm(surface_v) > .02 else "obstacle")
        relative = record[:3]+times[:, None]*surface_v-displacement
        minimum = _segments_minimum(relative)-BODY_RADIUS_M
        start = np.linalg.norm(relative[:, 0], axis=1)-BODY_RADIUS_M
        end = np.linalg.norm(relative[:, -1], axis=1)-BODY_RADIUS_M
        violations.append((label, _blocked(minimum, start, end, config.margin_m)))
    return violations


def action_filter(observation, proposed, config=SafetyConfig()):
    """Return a deterministic command and reason using only raw obs v2 and action.

    A hold requests zero velocity. Unobserved XY boundaries, threat extent and
    the previous slew state prevent any guarantee about the resulting motion.
    """
    obs = np.asarray(observation, dtype=np.float64)
    action = np.asarray(proposed, dtype=np.float64)
    if obs.shape != (42,) or not np.isfinite(obs).all():
        raise ValueError("Expected one finite 42-value observation v2")
    if action.shape != (3,) or not np.isfinite(action).all() or np.any(np.abs(action) > 1.):
        raise ValueError("Expected three finite normalized action components in [-1, 1]")
    initial = _risks(obs, action[None, :], config)
    reason = next((kind for kind, mask in initial if mask[0]), None)
    if reason is None:
        return FilterDecision(tuple(map(float, action)))
    alternatives = list(_alternatives(action, obs[:3]))
    candidates = np.stack([value for _, value in alternatives[1:]])
    blocked = np.logical_or.reduce([mask for _, mask in _risks(obs, candidates, config)])
    for index, (name, value) in enumerate(alternatives[1:]):
        if not blocked[index]:
            return FilterDecision(tuple(map(float, value)), reason, name)
    return FilterDecision((0., 0., 0.), reason, "hold", fallback=True)
