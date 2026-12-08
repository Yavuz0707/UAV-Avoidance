"""Tabular exports for the saved Task 13.9 logs."""

from collections import Counter
import csv

from task13_9_checkpoint import read_rows


OUTCOMES = ("goal", "physical_collision", "restricted_zone", "flight_boundary", "timeout", "fault")
VALIDATION_INTERVAL = 25_000


def learning_rows(runs):
    """Join validation snapshots to the previous training interval."""
    for option, folder in zip(("A", "B"), runs, strict=True):
        training = {row["decisions"]: row for row in read_rows(folder / "rollouts.jsonl")}
        validation = read_rows(folder / "validation.jsonl")
        for observation in validation:
            step = observation["decisions"]
            window = [record for end, record in training.items()
                      if step and step - VALIDATION_INTERVAL < end <= step]
            counts = Counter()
            for rollout in window:
                counts.update(rollout["outcomes"])
            valid = counts.total() - counts["fault"]
            episode_weighted_return = (
                sum(rollout["mean_episode_return"] * (rollout["episodes"] - rollout["outcomes"].get("fault", 0))
                    for rollout in window if rollout["mean_episode_return"] is not None) / valid
                if valid else None
            )
            yield {
                "option": option,
                "mode": observation["mode"],
                "decisions": step,
                "training_mean_return": episode_weighted_return,
                "training_lower_boundary_fraction": sum(row["lower_boundary"] for row in window) / valid if valid else None,
                **{f"training_{kind}": counts[kind] if window else None for kind in OUTCOMES},
                "validation_episodes": observation["episodes"],
                "validation_strict_success": observation["strict_success"],
                "validation_lower_boundary": observation["lower_boundary"],
                **{f"validation_{kind}": observation["counts"].get(kind, 0) for kind in OUTCOMES},
                "validation_mean_return": observation["mean_return"],
                "validation_mean_path_m": observation["mean_path_length_m"],
                "validation_mean_abs_action": observation["mean_abs_proposed_action"],
            }


def episode_rows(runs):
    """Export per-episode outcomes and preserve unavailable measurements."""
    for option, folder in zip(("A", "B"), runs, strict=True):
        for group in read_rows(folder / "validation.jsonl"):
            for trial in group["trials"]:
                yield {
                    "option": option,
                    "mode": group["mode"],
                    "checkpoint_decisions": group["decisions"],
                    **trial,
                    "min_goal_distance_m": trial.get("min_goal_distance_m"),
                    "fraction_time_in_goal_radius": trial.get("fraction_time_in_goal_radius"),
                }


def write_csv(path, records):
    rows = list(records)
    if not rows:
        raise ValueError(f"No saved observations for {path.name}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export_tables(output, runs):
    rows = list(learning_rows(runs))
    write_csv(output.with_suffix(".csv"), rows)
    write_csv(output.with_name("validation-episodes.csv"), episode_rows(runs))

    def number(value):
        return "—" if value is None else f"{value:.3f}"

    with output.with_suffix(".txt").open("w", encoding="utf-8") as handle:
        print("A: z = 1.0. B: z = 0.25. Validation columns are episode counts.", file=handle)
        print("Option  Checkpoint      Train return  Train lower  Success  Contact  Boundary  Timeout  Fault", file=handle)
        for row in rows:
            checkpoint = ("straight" if row["mode"] == "straight" else str(row["decisions"]))
            print(f"{row['option']:6}  {checkpoint:14}  {number(row['training_mean_return']):>12}"
                  f"  {number(row['training_lower_boundary_fraction']):>11}"
                  f"  {row['validation_strict_success']:7}  {row['validation_physical_collision']:7}"
                  f"  {row['validation_flight_boundary']:8}  {row['validation_timeout']:7}"
                  f"  {row['validation_fault']:5}", file=handle)
        print("Per-episode minimum goal distance and time in the goal radius are blank when unrecorded.", file=handle)
