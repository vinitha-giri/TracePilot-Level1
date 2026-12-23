# Phase 1: diagnostic reliability

## Verdict rules
- VERIFIED: symptom, all metric conditions and a confirming signal of a different kind hold.
- PROBABLE: partial support, missing confirmation, disagreeing sources, or confirmed causes explain under 50%.
- INCONCLUSIVE: symptom unusable or missing, or trace shares exceed 100%.
- UNKNOWN: every listed cause is refuted. NO_ANOMALY: symptom within threshold.

## Changes
- Added confirming signals (request traces, source database, broker, warehouse staging).
- A lookalike whose confirming signal is absent is rejected; new "lookalike" case and dashboard button.
- An older sample from the same source is no longer treated as a contradiction.
- Out-of-range values and invalid timestamps are excluded (a NaN timestamp used to crash).
- Each hypothesis states why it was accepted or rejected (API, dashboard, report).
- The dashboard no longer always shows "VERIFIER: PASSED".

## Behaviour change
Sources that send only the old metrics now get PROBABLE at best. See EVALUATION_SPEC.md for the new signals.
Tests that expected VERIFIED from metrics alone were updated to supply a confirming signal.

## Not done
- Confirming signals are synthetic; no real trace or database exporter exists.
- No event-ordering analysis, so delayed-fault detection is limited to the history fix.
- Cases and tests were written by the implementer. They are not independent evaluation.
- /api/state and /api/events still return fixed demo text (the dashboard does not use them).
- Older benchmark result files were not regenerated. Not tested on Windows or in a browser.
- Phases 2 to 6 are not started.
