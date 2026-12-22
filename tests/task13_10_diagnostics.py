"""Aggregate one episode of recorded physics and policy evidence."""

from collections import Counter


class EpisodeTrace:
    def __init__(self, seed, initial):
        self.seed = seed
        self.latest = initial
        self.samples = [{"decision": 0, "elapsed_sim_ns": 0,
                         "goal_distance_m": initial["goal_distance_m"],
                         "altitude_m": initial["altitude_m"]}]
        if "position_m" in initial:
            self.samples[0]["position_m"] = initial["position_m"]
        self.saturated = [0, 0, 0]
        self.absolute_rewards = Counter()
        self.rewards = Counter()
        self.latency_sum = 0.0

    def observe(self, info, latency_s):
        if info.get("layout_seed") != self.seed:
            raise ValueError("A validation episode switched its layout")
        if "goal_diagnostics" not in info:
            if info.get("sim_fault"):
                return
            raise ValueError("A completed step omitted its diagnostics")
        self.latest = info["goal_diagnostics"]
        proposed = info["proposed_action"]
        self.samples.append({
            "decision": len(self.samples),
            "elapsed_sim_ns": self.latest["elapsed_sim_ns"],
            "goal_distance_m": self.latest["goal_distance_m"],
            "altitude_m": self.latest["altitude_m"],
            "proposed_action": proposed,
            "applied_z": info["applied_action"][2],
            "body_z_m_s": info["body_twist_m_s"][2],
        })
        if "position_m" in self.latest:
            self.samples[-1]["position_m"] = self.latest["position_m"]
        for axis, command in enumerate(proposed):
            self.saturated[axis] += int(abs(command) > 0.95)
        terms = info["reward_terms"]
        self.rewards.update(terms)
        self.absolute_rewards.update({term: abs(value) for term, value in terms.items()})
        self.latency_sum += latency_s

    def finish(self, trial, outcome, sink):
        count = len(self.samples) - 1
        metrics = self.latest | {
            "complete": outcome is not None,
            "saturation_xyz": [hits/count for hits in self.saturated] if count else None,
            "reward_sums": dict(self.rewards),
            "absolute_reward_sums": dict(self.absolute_rewards),
            "terminal": outcome["terminal"] if outcome else None,
            "latency_samples": count,
            "latency_sum_s": self.latency_sum,
        }
        trial["diagnostics"] = metrics
        if sink is not None:
            sink(trial | {"trace": self.samples})
