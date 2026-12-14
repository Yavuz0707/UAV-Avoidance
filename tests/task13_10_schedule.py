"""Sequential resumable scheduling for the Task 13.10 sweep."""

from datetime import datetime, timezone
import json

from task13_9_checkpoint import append_row, read_rows, write_json


def schedule(output, plan, run_replica, *, jobs=None, prerequisite=None):
    output.mkdir(parents=True, exist_ok=True)
    plan_path = output / "plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text()) != plan:
        raise ValueError("Saved sweep plan differs from the requested schedule")
    write_json(plan_path, plan)

    def event(state, config, seed, *details):
        with (output / "events.log").open("a", encoding="utf-8") as stream:
            print(datetime.now(timezone.utc).isoformat(), state, config, seed, *details, file=stream)

    if jobs is None:
        jobs = ((config, seed) for config in plan["configs"] for seed in plan["seeds"])
    for config, seed in jobs:
        replica = output / config / f"seed-{seed}"
        if (replica / "complete.json").is_file() or (replica / "failed_twice.json").is_file():
            event("skip", config, seed)
            continue
        replica.mkdir(parents=True, exist_ok=True)
        dependency = prerequisite(config, seed) if prerequisite else None
        if dependency is not None and not dependency.is_file():
            event("blocked", config, seed, str(dependency))
            write_json(replica / "blocked.json", {"missing": str(dependency)})
            continue
        failure_log = replica / "failures.jsonl"
        failures = read_rows(failure_log)
        while len(failures) < 2:
            event("replica", config, seed)
            code = run_replica(config, seed, replica)
            if code == 0 and (replica / "complete.json").is_file():
                event("done", config, seed)
                break
            failure = {"exit_code": code, "recorded_at": datetime.now(timezone.utc).isoformat()}
            append_row(failure_log, failure)
            failures.append(failure)
            event("failed", config, seed, code)
            if len(failures) == 1:
                event("retry", config, seed)
        else:
            event("failed_twice", config, seed, failures[-1]["exit_code"])
            write_json(replica / "failed_twice.json", {"configuration": config, "seed": seed,
                                                       "failures": failures})
