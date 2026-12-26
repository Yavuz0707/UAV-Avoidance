# Task 14.4 finalist launch

The detached runner archives the committed amendment, frozen policy implementation, offline runtime and original screening journals in a read-only snapshot at `/home/yavuz/.local/state/uav-avoidance/task14-4/snapshot`. Outputs are written under `results/task14-4-apf-finalists/`. The source commit and digests are recorded in `launch.json`.

The run imports the 120 existing rows per finalist and adds 180 unique rows per finalist on 200020–200049. The planned TUNING total is **3,600**, including the original 2,520 scored cases. Configure eight workers, same-layout startup retry, and the frozen 13.13 fault budget of three tolerated faults with the 0.5% limit applied from episode 50 after that allowance. Preserve incomplete evaluations and the existing episode retry limit. Resuming uses the same snapshot and per-candidate journals.

The runner records per-family full TUNING results, gate flags, spread-aware ranks and indistinguishable pairs. It may open confirmation only for a single eligible configuration selected by the registered final rule. The frozen selection and its TUNING digest are written before the first confirmation dispatch. Each confirmation layout is dispatched only once, and incomplete attempts remain visible. No test layout is allocated. Chart work stays outside the launcher.

At the observed default episode length and roughly 130 decisions/s, the 1,080 new TUNING cases would take about 32 minutes. The 300-decision upper length implies about 42 minutes before overhead. If confirmation runs, it adds 300 episodes. The planning reserve is **one hour**.

```bash
bash scripts/run_task14_4_apf_finalists.sh --verify
bash scripts/status_task14_4_apf_finalists.sh
bash scripts/run_task14_4_apf_finalists.sh --stop
```

Use the launcher without arguments for a checkpointed resume. [Registered amendment](task14-1-apf-tuning-protocol.md)
