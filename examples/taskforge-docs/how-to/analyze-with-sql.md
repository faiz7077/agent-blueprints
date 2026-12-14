# How to analyze runs with SQL

Use this guide to load every run into a local DuckDB database and query it.

```bash
.venv/bin/python -m taskforge warehouse --runs runs
```

This builds `taskforge.duckdb` with three tables, `runs`, `tasks` and `attempts`, and rebuilds them each time,
so running it twice is safe. It then runs the queries in `sql/analysis.sql`: the funnel and yield by run,
outcomes by task family, rejection reasons, what the harden and clarify stages rescued, the hidden tests the
model fails most, and near-miss attempts.

To use your own queries, pass a file with `--sql my-queries.sql`.
