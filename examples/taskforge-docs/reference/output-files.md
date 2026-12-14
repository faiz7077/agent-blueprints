# Output files

Every `taskforge run` writes a directory under `runs/` (change it with `--out`), named after `--name` or a
timestamp.

| File | Contents |
|---|---|
| `report.json` | The run summary: `config`, `funnel`, `clarify`, `harden`, `rejections`, `calibration`, `solve_rates`, `yield`, `generator_usage`, `solver_usage`, `sandbox`, `elapsed_sec`, `generation_failures`. |
| `all_tasks.jsonl` | Every task, including rejected ones with their rejection reason. The full audit trail. |
| `dataset.jsonl` | Shipped tasks only, one JSON object per line. |
| `dataset.parquet` | The same shipped tasks as Parquet (zstd-compressed). |
| `envs/<task_id>/` | One runnable RL environment per shipped task. |

## Fields in `dataset.jsonl`

`task_id`, `family`, `entry_point`, `prompt`, `starter_code`, `golden_solution`, `tests`, `status`,
`target_model`, `solve_rate`, `solve_rate_ci_low`, `solve_rate_ci_high`, `attempts`, `metadata`.

## RL environment layout

```
envs/<task_id>/
  prompt.md                 task statement shown to the agent
  task.json                 metadata, reward definition, measured solve rate
  environment/solution.py   starter code the agent edits
  environment/Dockerfile
  tests/test_solution.py    hidden tests
  tests/runner.py
  solution/solution.py      golden solution (hidden)
  run_tests.sh              prints {"results": ..., "reward": 0.0-1.0}
```

```bash
envs/<task_id>/run_tests.sh                               # starter code -> reward 0.0
envs/<task_id>/run_tests.sh envs/<task_id>/solution/solution.py   # golden -> reward 1.0
```
