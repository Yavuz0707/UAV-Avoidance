"""Pre-registered Task 13.10 choices and validation scope."""

from dataclasses import asdict, replace

from uav_avoidance.environment_contract import RewardWeights

DIAGNOSTIC_SEEDS = tuple(range(200000, 200020))
TUNING_SEEDS = tuple(range(200000, 200050))
# Reserved for a later, separately authorized confirmation workflow.
CONFIRMATION_SEEDS = tuple(range(200050, 200100))
TRAIN_SEEDS = (0, 1)
ROUND_TWO_SEEDS = (2, 3, 4)
TUNING_CHECKPOINTS = (100_000, 150_000)
DIAGNOSTIC_CHECKPOINTS = (100_000, 125_000, 150_000)
DECISIONS = 150_000
ESTIMATE_S = 55 * 60
WORKERS = 8

# Advisor-unconfirmed one-factor candidates relative to B.
CHANGES = {
    "C0": {},
    "C1": {"goal": 10.0},
    "C2": {"progress": 2.0},
    "C3": {"slew_delta": 0.25},
    "C4": {"action_change": 0.10},
    "C5": {"ent_coef": 0.005},
    "C6": {"learning_rate": 0.0001},
    "C7": {"z_action_scale": 0.50},
    "C8": {"z_action_scale": 0.10},
}
ADMITTED = ("C0", "C1", "C2", "C3", "C4", "C5")
ROUND_TWO = ("C0", "C2", "C3", "C7")


def round_plan(round_number):
    configs, seeds = {1: (ADMITTED, TRAIN_SEEDS), 2: (ROUND_TWO, ROUND_TWO_SEEDS)}[round_number]
    return {"configs": list(configs), "seeds": list(seeds), "estimate_s": ESTIMATE_S}


def configuration(identifier, round_number=1):
    if identifier not in round_plan(round_number)["configs"]:
        raise ValueError(f"{identifier} is outside the registered round {round_number} budget")
    change = CHANGES[identifier]
    weight = RewardWeights()
    weights = replace(weight, **{key: value for key, value in change.items() if key in asdict(weight)})
    return {
        "id": identifier,
        "z_action_scale": change.get("z_action_scale", 0.25),
        "slew_delta": change.get("slew_delta", 0.50),
        "reward": asdict(weights),
        "ent_coef": change.get("ent_coef", 0.0),
        "learning_rate": change.get("learning_rate", 0.0003),
        "advisor_confirmed": False,
    }


def validation_seeds(scope):
    if scope == "diagnostics":
        return DIAGNOSTIC_SEEDS
    if scope == "tuning":
        return TUNING_SEEDS
    raise ValueError("Confirmation and sealed test seeds are unavailable to this runner")
