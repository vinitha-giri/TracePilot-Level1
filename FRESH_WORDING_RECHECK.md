# Fresh-wording recheck after conservative context filtering

Date: 2026-12-23

## Change

The generic investigator now filters clauses that describe documentation, runbooks,
unit tests, support macros, dashboards, reminders, hypothetical/chaos exercises,
configuration intent, and preventive changes before they can count as observed
failure evidence. The filter is clause-scoped, so a separate operational failure
clause in the same record can still be considered. Authentication wording such as
"turned down because the key is no longer valid" is now mapped to the authentication
and permissions domain.

## Recheck result

Command:

```bash
python -B evaluate_generic.py examples/adversarial_fresh.json
```

| Measure | Before | After |
|---|---:|---:|
| Clear incident recall | 0.875 | 1.000 |
| Diagnosis precision | 0.636 | 1.000 |
| Benign false-positive rate | 0.400 | 0.000 |
| Abstention rate | 0.389 | 0.556 |
| Evidence relevance accuracy | 0.500 | 1.000 |
| Root-cause attribution accuracy | 1.000 | 1.000 |

The run correctly diagnosed all 8 clear examples and abstained on all 10 harmless
examples in this file.

## Important evaluation qualification

These 18 cases were authored during development and were visible while the rules
were changed. They are now **development regression data**, not a blind holdout,
independent benchmark, or proof of generalisation. The 100% figures above must not
be presented as independent accuracy or production performance. An independent
reviewer must still create and freeze a new unseen dataset before the rules are
changed again. The updated abstention rate is higher by design: the system prefers
an inconclusive result over a diagnosis based on a harmless mention.

The change does not establish complete live production-system investigation,
statistical confidence calibration, or real-world RCA accuracy. Confidence remains
an uncalibrated heuristic. Existing Prometheus and OTLP boundaries remain read-only.
