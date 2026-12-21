"""Discover core and benchmark tests without training or sealed-layout fixtures."""

import argparse
from pathlib import Path
import unittest

SEALED_LAYOUT_TESTS = {
    "test_test_split_requires_explicit_opt_in",
    "test_catalog_maps_thesis_families_and_preserves_old_manifest_digest",
    "test_live_workloads_reject_even_explicitly_loaded_test_and_train_specs",
    "test_sealed_layout_cannot_be_materialized_or_ranked_by_default",
    "test_threat_cap_and_composition_across_splits",
}


def test_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from test_cases(item)
        else:
            yield item


def forbidden_setup(cls):
    raise AssertionError("The checkpoint-training fixture must not initialize")


def check_live_interfaces(plugin):
    from gymnasium.utils.env_checker import check_env
    import numpy as np
    from stable_baselines3.common.env_checker import check_env as check_sb3
    from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
    from uav_avoidance.environment_vec import IsolatedVecEnv

    family = "s2_narrow_passage"
    options = {"family": family, "layout_seed": 200000}
    config = EnvironmentConfig(plugin, split="validation", families=(family,),
                               observation_version="v2", retry_startup=True)

    class FixedLayoutEnv(UAVAvoidanceEnv):
        def reset(self, *, seed=None, options=None):
            # The checkers reset without options. Always pin the TUNING layout.
            return super().reset(seed=seed, options={"family": family, "layout_seed": 200000})

    with FixedLayoutEnv(config) as env:
        check_env(env, skip_render_check=True)
        print("PASS: live Gymnasium env_checker on S2 layout 200000")
        check_sb3(env, skip_render_check=True)
        print("PASS: live Stable-Baselines3 env_checker on S2 layout 200000")
    vec = IsolatedVecEnv(config, 1, seed=0, repeat_selected_layout=True)
    try:
        vec.set_options(options)
        initial = vec.reset()
        assert initial.shape == (1, 42) and vec.observation_space.contains(initial[0])
        after, _, done, info = vec.step(np.zeros((1, 3), dtype=np.float32))
        assert after.shape == (1, 42) and vec.observation_space.contains(after[0])
        assert not done[0] and not info[0]["sim_fault"]
        print("PASS: live isolated VecEnv reset and step, shape (1, 42)")
    finally:
        vec.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-interfaces", action="store_true")
    parser.add_argument("--plugin", type=Path, default=Path("/plugin.so"))
    args = parser.parse_args()
    if args.live_interfaces:
        return check_live_interfaces(args.plugin)
    passed = True
    for root in ("tests", "tests/benchmarks"):
        suite = unittest.TestLoader().discover(root)
        for case in test_cases(suite):
            cls = type(case)
            if cls.__name__ == "PPOCheckpointTests":
                cls.__unittest_skip__ = True
                cls.__unittest_skip_why__ = "Class setup trains a checkpoint"
                cls.setUpClass = classmethod(forbidden_setup)
            elif case._testMethodName in SEALED_LAYOUT_TESTS:
                method = getattr(cls, case._testMethodName)
                method.__unittest_skip__ = True
                method.__unittest_skip_why__ = "Accesses sealed layouts or artifacts"
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        passed = result.wasSuccessful() and passed
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
