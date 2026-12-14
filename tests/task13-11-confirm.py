"""One deterministic confirmation per final C2 checkpoint selected in f9701f4."""

import json
from pathlib import Path
import runpy

from task13_9_checkpoint import checkpoints, write_json
from task13_10_protocol import configuration
from uav_avoidance.environment_contract import RewardWeights

ROOT = Path("results")


def main():
    output = ROOT / "task13-11/confirmation"
    output.mkdir(exist_ok=True)
    selection = json.loads((output.parent / "tie-break.json").read_text())
    if selection["selected"] != "C2":
        raise ValueError("Confirmation requires the committed C2 selection")
    evaluate = runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))["evaluate_group"]
    for seed in range(5):
        source = ROOT / ("task13-10-sweep" if seed < 2 else "task13-10-sweep-r2") / "C2" / f"seed-{seed}"
        if not (source / "complete.json").is_file():
            raise ValueError(f"Incomplete training seed {seed}")
        entry, = (row for row in checkpoints(source) if row["decisions"] == 150_000)
        config = configuration("C2", 1 if seed < 2 else 2)
        final = output / f"seed-{seed}.json"
        if final.exists():
            continue
        marker = output / f"seed-{seed}.started"
        with marker.open("x", encoding="utf-8") as stream:
            print(entry["ppo"]["sha256"], file=stream)
        row = evaluate(source, entry, 8, scale=config["z_action_scale"], seeds=tuple(range(200050, 200100)),
                       diagnostics_band=2.0,
                       environment_options={"reward": RewardWeights(**config["reward"]),
                                            "slew_delta": config["slew_delta"],
                                            "fault_log": output / f"worker-faults-seed-{seed}.jsonl"})
        assert [x["seed"] for x in row["trials"]] == list(range(200050, 200100))
        write_json(final, row | {"training_seed": seed, "configuration": "C2", "subset": "confirmation",
                                 "model_sha256": entry["ppo"]["sha256"]})
        print(seed, row["counts"], row["faults"], row["wall_s"], flush=True)


if __name__ == "__main__":
    main()
