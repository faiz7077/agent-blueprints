# How to review task quality

Calibration tells you how hard a task is, not whether it is fair. Use these commands after a run to check
that each hidden test follows from the prompt, and to compare human and AI grading.

## Audit fairness with an LLM judge

```bash
.venv/bin/python -m taskforge audit runs/<run>/dataset.jsonl --judge groq
```

The judge reads each prompt with its hidden tests and marks, test by test, whether the prompt states the
behavior being checked. Results go to `audit.jsonl` unless you pass `--out`.

## Compare human and AI grading

1. Sample model attempts into a blind grading sheet (30 by default):

   ```bash
   .venv/bin/python -m taskforge grade-sheet runs/<run> --out grading
   ```

2. Fill in `grading/human_grades.csv` yourself.
3. Have an LLM judge grade the same items with the same rubric:

   ```bash
   .venv/bin/python -m taskforge ai-grade grading --judge groq
   ```

4. Compare the two:

   ```bash
   .venv/bin/python -m taskforge agreement grading
   ```

   This reports verdict agreement and Cohen's kappa, and writes every disagreement to `grading/agreement.md`.

## Write review notes

```bash
.venv/bin/python -m taskforge review-templates runs/<run>
```

This writes one review note per shipped task to `examples/reviews` (change it with `--out`).
