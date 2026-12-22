"""Versioned nominal altitudes and reset commands for civilian simulation."""

from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class EnvironmentProfile:
    altitude_m: float
    climb_speed_m_s: float


PROFILES = {
    "v2": EnvironmentProfile(0.45, 0.10),
    "v3": EnvironmentProfile(0.55, 0.124),
}
V3_HOVER_ALTITUDE_TOLERANCE_M = 0.020
V3_HOVER_SPEED_TOLERANCE_M_S = 0.015
V3_HOVER_SPAN_TOLERANCE_M = 0.009
V3_HOVER_WINDOW_TICKS = 150


def environment_profile(version):
    if not isinstance(version, str) or version not in PROFILES:
        raise ValueError(f"Unknown environment version: {version!r}")
    return PROFILES[version]


def apply_environment_profile(spec, version):
    """Keep the base layout identity and all geometry except start and goal Z."""
    profile = environment_profile(version)
    if version == "v2":
        return spec
    altitude = profile.altitude_m
    layout = replace(spec.layout, start=(*spec.layout.start[:2], altitude),
                     goal=(*spec.layout.goal[:2], altitude))
    route = tuple((*point[:2], altitude) for point in spec.route)
    return replace(spec, layout=layout, route=route)
