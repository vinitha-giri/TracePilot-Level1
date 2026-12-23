# Synthetic holdout benchmark

Run with:

```bash
python -B holdout_benchmark.py
```

The benchmark uses a fixed seed by default and evaluates 600 generated cases across three scenarios and four conditions: clean, moderate noise, severe noise and unknown cause.

## Latest run (seed 2026, 50 cases per scenario/condition)

| Metric | Result |
|---|---:|
| Precision | 100.00% |
| Recall | 57.33% |
| Specificity | 100.00% |
| F1 | 72.88% |
| False-positive rate | 0.00% |
| False-negative rate | 42.67% |

| Condition | Cases | Verification coverage | Incorrect verified |
|---|---:|---:|---:|
| Clean | 150 | 100.00% | 0 |
| Moderate noise | 150 | 62.00% | 0 |
| Severe noise | 150 | 10.00% | 0 |
| Unknown cause | 150 | 0.00% | 0 |

## Why the verifier is stricter

The independent verifier now requires all of the following before it can approve a diagnosis: evidence score ≥ 0.65, at least 3 independent supporting signals, a lead margin ≥ 0.15 over the next hypothesis, at least 2 evidence types, and no material contradiction. This is a safety-first trade-off: the benchmark's incorrect verified diagnoses fell from 11 across moderate/severe noise to zero, while verification coverage fell. In severe noise, the system abstains on most cases rather than risk unsupported blame.

## Important protocol clarification

Unknown-cause cases contain observable but unmapped evidence, with no valid support or contradiction mapping to the known candidates. The verifier abstains in all 150 such cases. This is the correct synthetic test for an open-world candidate set, but it does **not** prove detection of every novel real-world failure.

## Interpretation and limitations

- Clean cases verify all canonical known causes.
- Moderate and severe conditions inject missing or misattributed evidence; lower coverage is intentional where the verifier cannot establish sufficient support.
- The 100% precision and specificity values apply only to this deterministic synthetic generator and this seed/configuration. They are not real-world or production performance estimates.
- Recall is lower because the stricter verifier abstains when evidence is incomplete or noisy.
- The confidence score remains a heuristic and is not statistically calibrated.
- An independent labelled evaluation set, including real traces/logs/changes and adversarial telemetry, is required before production claims.

The machine-readable output, including seed, per-condition counts, calibration audit and protocol limitations, is in `HOLDOUT_RESULTS.json`.
