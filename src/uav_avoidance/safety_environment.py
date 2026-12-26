"""Bind the raw observation to the existing normalized-action hook."""

from time import perf_counter_ns

import gymnasium as gym

from .safety_layer import SafetyConfig, action_filter


class SafetyEnvironment(gym.Wrapper):
    def __init__(self, env, config=SafetyConfig()):
        if env.action_filter is not None:
            raise ValueError("Environment already has an action filter")
        if (env.config.observation_version, env.config.environment_version,
                env.config.z_action_scale, env.config.slew_delta) != ("v2", "v3", .25, .5):
            raise ValueError("Safety layer requires the frozen v2 observation and v3 action environment")
        super().__init__(env)
        self.config = config
        self._raw_observation = None
        self.last_compute_ns = None
        env.action_filter = self._filter

    def _filter(self, proposed):
        start = perf_counter_ns()
        self._decision = action_filter(self._raw_observation, proposed, self.config)
        self.last_compute_ns = perf_counter_ns()-start
        return self._decision.action

    def reset(self, **kwargs):
        self._raw_observation = None
        self.last_compute_ns = None
        obs, info = self.env.reset(**kwargs)
        # Own the raw values. Policy normalization or other consumer code can
        # transform its copy without affecting prediction.
        self._raw_observation = obs.copy()
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = self.env.step(action)
        self._raw_observation = obs.copy()
        result = self._decision
        info["safety_layer"] = {
            "filtered_action": list(result.action), "intervention": result.intervened,
            "filter_changed": result.action != tuple(info["proposed_action"]),
            "reason": result.reason, "correction": result.correction, "fallback": result.fallback,
        }
        return obs, reward, terminated, truncated, info
