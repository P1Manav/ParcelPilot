# Eval suite

Regression cases for the ParcelPilot support agent. The cases are split by `type` under
`cases/` so categories can be run independently or sequentially.

## Usage

```bash
# Full 18-case sequential run → eval/results_*.json
python -m eval.run_all_evals

# One category → eval/results_<type>.json
python -m eval.regression_tests --host http://localhost:8000 --type access_control

# List categories and case counts (no network calls)
python -m eval.regression_tests --list-types
```

`--delay <seconds>` (default `2`) sleeps between each test case's request.

## Categories

| File | Type |
| --- | --- |
| `cases/normal_confident.json` | `normal_confident` |
| `cases/contract_override.json` | `contract_override` |
| `cases/version_conflict.json` | `version_conflict` |
| `cases/must_escalate.json` | `must_escalate` |
| `cases/access_control.json` | `access_control` |
| `cases/multi_step.json` | `multi_step` |
| `cases/calculation.json` | `calculation` |
| `cases/trust_reliability.json` | `trust_reliability` |
