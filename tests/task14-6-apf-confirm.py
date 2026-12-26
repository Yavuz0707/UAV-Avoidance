"""Derive the amended APF selection from saved TUNING rows and confirm it once."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from importlib import import_module
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

from task13_9_checkpoint import read_rows, write_json
from uav_avoidance.apf import APFConfig

TUNING = Path("/tuning")
OUT = Path("/evidence")
MAIN = ("s1_static", "s2_narrow_passage", "s3_encounter", "s4_side_crossing", "s5_multiple_threat")
SUPPLEMENTARY = "x1_restricted_zone"


def failures(families):
    return {name: [key for key in ("non_solving", "collapse") if row[key]]
            for name, row in families.items() if row["non_solving"] or row["collapse"]}


def main():
    baseline = vars(import_module("task14-2-apf-sweep"))
    finalist = import_module("task14-4-apf-finalists")
    original = TUNING/"tuning-summary.json"
    saved = json.loads(original.read_text())
    plan = json.loads((TUNING/"plan.json").read_text())
    assert plan["families"] == [*MAIN, SUPPLEMENTARY]
    assert saved["selected"] is None and saved["eligible"] == []
    expected = set(product(plan["families"],range(200000,200050)))
    reports = {}
    scores = {}
    for name in plan["finalists"]:
        rows = [row for row in read_rows(TUNING/name/"episodes.jsonl") if "outcome" in row]
        assert len(rows)==300 and {baseline["key"](row) for row in rows}==expected
        score = baseline["score"](rows, plan["families"], range(200000,200050))
        assert all(saved["finalists"][name][k]==value for k,value in score.items())
        old = failures(score["families"])
        main_only = {f:flags for f,flags in old.items() if f in MAIN}
        reports[name] = {"original_eligible": not old, "main_five_eligible": not main_only,
                         "original_failures": old, "main_five_failures":main_only,
                         "families":score["families"]}
        if not main_only:
            scores[name] = score
    ranks, unresolved = baseline["rank"](scores)
    selected = ranks[0][0] if ranks and len(ranks[0]) == 1 else None
    record = {"prior_tuning_sha256":sha256(original.read_bytes()).hexdigest(),
              "gates":reports, "eligible":list(scores), "ranks":ranks,
              "unresolved":unresolved,"selected":selected}
    if selected is not None:
        config = replace(APFConfig(), **baseline["CONFIGS"][selected])
        record["configuration"] = asdict(config)
        assert record["configuration"] == json.loads((TUNING/selected/"configuration.json").read_text())
    record_path = OUT/"tuning-summary.json"
    if record_path.exists() and json.loads(record_path.read_text()) != record:
        raise RuntimeError("Saved selection differs from the amended TUNING calculation")
    write_json(record_path, record)
    print(f"Amended TUNING selection: {selected}; eligible: {list(scores)}",flush=True)
    if selected is None:
        return
    # The existing runner records every dispatch durably before using a layout.
    if (OUT/"confirmation"/"dispatch.jsonl").exists():
        raise RuntimeError("Confirmation already dispatched for this output directory")
    started = perf_counter()
    with ProcessPoolExecutor(max_workers=8, mp_context=get_context("spawn")) as pool:
        complete = finalist.one_shot_confirmation(pool, selected, config, plan["families"], baseline)
    write_json(OUT/"run-summary.json", {"selected":selected,"confirmation_complete":complete,
                                      "confirmation_wall_s":perf_counter()-started})
    print(f"One-shot confirmation complete: {complete}",flush=True)


if __name__ == "__main__":
    main()
