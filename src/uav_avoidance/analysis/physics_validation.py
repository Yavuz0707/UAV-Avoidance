"""Analytic checks for timestamped measurements of a passive cube and marker."""

from bisect import bisect_left
from collections import Counter
from itertools import pairwise
from math import atan2, dist, hypot, sqrt
from statistics import fmean

from ..state import QuaternionOrientation

STEP_NS = 1_000_000
FREE_NS = (100_000_000, 380_000_000)
REST_NS = (1_100_000_000, 1_900_000_000)
REFERENCE_NS = (200_000_000, 300_000_000, 350_000_000,
                1_200_000_000, 1_500_000_000, 1_800_000_000)
START_Z_M, REST_Z_M, GRAVITY_M_S2 = 1.2, 0.3, 9.81
ORIGIN = (1.25, -2.5, 0.75)
MARKER_Q_XYZW = tuple(component / sqrt(30) for component in (1, 2, 3, 4))
MARKER_Q = QuaternionOrientation(*MARKER_Q_XYZW)
AXES = ("marker_x", "marker_y", "marker_z")
LOCAL_PROBES = dict(zip(AXES, ((0.4, 0, 0), (0, 0.5, 0), (0, 0, 0.6)), strict=True))
# Analytic rotation columns for (1, 2, 3, 4) / sqrt(30), scaled by each probe offset.
WORLD_PROBES = {
    "marker_x": tuple(0.4 * n / 30 for n in (4, 28, -10)),
    "marker_y": tuple(0.5 * n / 30 for n in (-20, 10, 20)),
    "marker_z": tuple(0.6 * n / 30 for n in (22, 4, 20)),
}
LIMITS = {
    "marker_translation_m": 1e-6,
    "marker_angle_rad": 1e-6,
    "marker_axis_m": 1e-6,
    "max_gap_ns": 65_000_000,
    "min_fall_samples": 8,
    "min_rest_samples": 20,
    "fall_max_m": 0.003,
    "fall_rmse_m": 0.002,
    "gravity_error_m_s2": 0.15,
    "rest_max_m": 0.003,
    "rest_span_m": 0.001,
    "repeat_max_m": 0.002,
}


def timestamp_audit(times, step_ns):
    """Count unseen step slots between observed endpoints, independent of their cause."""
    counts = Counter(times)
    ordered = sorted(counts)
    gaps = [later - earlier for earlier, later in pairwise(ordered)]
    return {
        "observations": len(times),
        "first_ns": ordered[0] if ordered else None,
        "last_ns": ordered[-1] if ordered else None,
        "duplicate_observations": len(times) - len(ordered),
        "backward_transitions": sum(a > b for a, b in pairwise(times)),
        "off_step_grid": sum(count for stamp, count in counts.items() if stamp % step_ns),
        "max_gap_ns": max(gaps, default=None),
        "unobserved_step_slots": sum(max(0, gap // step_ns - 1) for gap in gaps),
    }


def alignment_audit(pose_times, clock_times, stats_times):
    """Join on exact simulation time, leaving ambiguous duplicate stamps unjoined."""
    poses, clocks, stats = map(Counter, (pose_times, clock_times, stats_times))
    return {
        name: sum(poses[stamp] == 1 and other[stamp] == 1 for stamp in poses)
        for name, other in (("pose_clock_exact", clocks), ("pose_statistics_exact", stats))
    } | {
        "pose_all_three_exact": sum(poses[t] == clocks[t] == stats[t] == 1 for t in poses),
        "pose_frames_without_unique_clock": sum(
            count for t, count in poses.items() if count != 1 or clocks[t] != 1),
        "pose_frames_without_unique_statistics": sum(
            count for t, count in poses.items() if count != 1 or stats[t] != 1),
    }


def rotate(q, vector):
    """Rotate a body-frame vector with a unit quaternion in x, y, z, w order."""
    x, y, z = vector
    tx, ty, tz = (2 * (q.y * z - q.z * y), 2 * (q.z * x - q.x * z),
                  2 * (q.x * y - q.y * x))
    return (x + q.w * tx + q.y * tz - q.z * ty,
            y + q.w * ty + q.z * tx - q.x * tz,
            z + q.w * tz + q.x * ty - q.y * tx)


def marker_errors(origin, orientation, probes):
    actual = (orientation.x, orientation.y, orientation.z, orientation.w)
    expected = (MARKER_Q.x, MARKER_Q.y, MARKER_Q.z, MARKER_Q.w)
    # q and -q encode the same rotation.
    minus = dist(actual, expected)
    plus = hypot(*(a + b for a, b in zip(actual, expected, strict=True)))
    angle = 4 * atan2(min(minus, plus), max(minus, plus))
    axis = 0.0
    for name in AXES:
        probe = probes[name]
        offset = tuple(a - b for a, b in zip(probe, origin, strict=True))
        axis = max(axis, dist(offset, WORLD_PROBES[name]),
                   dist(rotate(orientation, LOCAL_PROBES[name]), offset))
    return dist(origin, ORIGIN), angle, axis


def expected_z(stamp_ns):
    return START_Z_M - 0.5 * GRAVITY_M_S2 * (stamp_ns / 1e9) ** 2


def trajectory_metrics(heights):
    """Score unique time samples within the declared fall and rest windows."""
    report = {}
    for name, window in (("fall", FREE_NS), ("rest", REST_NS)):
        start, end = window
        stamps = sorted(t for t in heights if start <= t <= end)
        gaps = [b - a for a, b in pairwise([start, *stamps, end])]
        block = {"samples": len(stamps), "max_gap_including_edges_ns": max(gaps)}
        if stamps and name == "fall":
            terms = [(t / 1e9) ** 2 / 2 for t in stamps]
            errors = [heights[t] - expected_z(t) for t in stamps]
            block |= {
                "max_abs_m": max(map(abs, errors)),
                "rmse_m": sqrt(fmean(e * e for e in errors)),
                "fitted_gravity_m_s2": (
                    sum(a * (START_Z_M - heights[t]) for a, t in zip(terms, stamps, strict=True))
                    / sum(a * a for a in terms)
                ),
            }
        if stamps and name == "rest":
            values = [heights[t] for t in stamps]
            block |= {"mean_height_m": fmean(values), "span_m": max(values) - min(values),
                      "max_abs_m": max(abs(z - REST_Z_M) for z in values)}
        report[name] = block
    return report


def reference_heights(heights):
    """Interpolate only between adjacent observations inside one analysis window."""
    values = {}
    for target in REFERENCE_NS:
        lo, hi = FREE_NS if target <= FREE_NS[1] else REST_NS
        stamps = sorted(t for t in heights if lo <= t <= hi)
        index = bisect_left(stamps, target)
        if target in heights:
            values[str(target)] = heights[target]
        elif 0 < index < len(stamps):
            left, right = stamps[index - 1:index + 1]
            if right - left <= LIMITS["max_gap_ns"]:
                values[str(target)] = heights[left] + ((target - left) / (right - left)
                                                       * (heights[right] - heights[left]))
    return values


def repeatability(trials):
    """Report cross-trial range at each shared reference time, including missing trials."""
    result = {}
    for stamp in map(str, REFERENCE_NS):
        values = [trial[stamp] for trial in trials if stamp in trial]
        result[stamp] = {"trials": len(values),
                         "span_m": max(values) - min(values) if len(values) >= 2 else None}
    return result


def exact_repeatability(trials):
    """Compare heights only at stamps observed directly in every trial."""
    shared = set.intersection(*(set(trial) for trial in trials)) if len(trials) >= 2 else set()
    report = {}
    for name, (start, end) in (("fall", FREE_NS), ("rest", REST_NS)):
        spans = []
        for stamp in sorted(t for t in shared if start <= t <= end):
            heights = [trial[stamp] for trial in trials]
            spans.append(max(heights) - min(heights))
        report[name] = {"shared_timestamps": len(spans), "max_span_m": max(spans, default=None)}
    return report
