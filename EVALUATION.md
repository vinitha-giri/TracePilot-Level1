> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# Evaluation protocol

## How to run a blind comparison

An independent author prepares two UTF-8 JSON Lines files with one object per line and unique opaque case IDs. Keep the answer key on the evaluator's machine. Only public observations go to the prediction machine. Do not include the fault label in IDs, text, filenames, asset names, category values or arbitrary metadata. Use sanitized synthetic data. Freeze the case set, proof sets, model, prices, budgets and code revision before predicting. Save the predictions before grading.

The author may generate **format examples** with `python -B evaluate.py --export-dev`. That command combines development fixtures and grading locally for convenience. It writes examples under `output/development`. Do not use it to generate an independent holdout. The blind runner `benchmark.py` never imports the development generator or grader. It accepts no key argument. The investigator receives only an allowlisted read callable. Process separation is not a sandbox. Keep actual held-out labels outside the runner's filesystem permissions.

### Public observations

Here is one complete public line with a missing investigation history.

    {"id":"Q7","snapshot":{"alert":{"at":"2030-05-02T12:00:00Z","target":"t","observed":20,"threshold":10,"metric":"reported_lag_minutes","comparator":">="},"metrics":{"source":"metrics","as_of":"2030-05-02T12:00:00Z","records":[{"id":"E-0123456789ab","at":"2030-05-02T12:00:00Z","component":"t","last_write_utc":"2030-05-02T11:40:00Z"}]}}}

The snapshot contains exactly one alert and up to five source envelopes. Missing sources may be omitted. Each envelope contains `source`, `as_of` matching the alert, `records` and optionally `unavailable_after` (UTC time or null). A known gap before the alert disqualifies that source. All records require unique IDs matching `E-[0-9a-f]{12}`, UTC `at` and a structural `component`. Use short non-personal identifiers. The connector discards free text. Only direct target watermarks belong in `last_write_utc`.

| Source | Additional fields |
| --- | --- |
| metrics | last_write_utc for the measured target, latest_observed_write_utc for a monitor |
| lineage | downstream, with the record timestamp indicating when the edge is known to apply |
| runs | outcome (success, failed or blocked), rows_in, rows_out, optional retry_of, dimensions (field to category to integer count), applied_filter. Request records can have http_status and received_fields. |
| contracts | fields for a producer or required for a consumer |
| changes | field and allowed for a versioned allowlist |

A filter fingerprint is `hashlib.sha256(json.dumps(allowed).encode()).hexdigest()[:12]` using Python's default JSON formatting and the exact order. Opaque record IDs need only be unique. Use normalized UTC times with seconds and optionally microseconds. The current lab assumes simultaneous records on a dependency edge can refer to one batch. Avoid mixing multiple unlinked requests under a single timestamp if truth requires a unique match.

### Private answers

Here is the matching private line.

    {"id":"Q7","verdict":"incident","kind":"insufficient","causes":[],"finding_proofs":[["alert","E-0123456789ab"]],"cause_proofs":[]}

- `verdict` is incident, false_alarm or undetermined. An unconfirmed alert uses undetermined and insufficient. A false alarm uses false_alarm for both fields.
- `kind` for an incident is single, multiple (additive contributors), interacting, ambiguous or insufficient. The last two have empty causes. In interacting cases list damaging contributors only. A consistently protective factor can reduce loss without being blamed.
- `causes` is an unordered distinct subset of configuration, input_shift, contract, dependency and authorization. Use the cause supported by available evidence. If a privately known fault cannot be identified from the public observation, label that observation insufficient or ambiguous.
- Each proof is a complete set of record IDs. A finding proof includes the literal `alert` plus the relevant direct measurement when available. Each cause proof should include the time-valid path, matching run records and required change or contract history. Annotate alternative valid paths as separate proofs. For no supported cause, supply an empty outer cause array. A proof must be present in full. Additional references must belong to an annotated alternative for the same claim.
- Labels and proofs are authored independently of predictions. The grader rejects missing, duplicate and extra cases, altered snapshot hashes, unsupported IDs in proofs and mixed prediction arms. Hashes detect mismatches, not malicious tampering.

### PowerShell workflow

From the project root with Python 3.10+ selected, the following commands exercise both sides on known fixtures. For external evaluation, replace the paths and run only prediction on the blind machine.

    python -B evaluate.py --export-dev
    $d = 'output\development'
    python -B benchmark.py "$d\public.jsonl" --arm A | Set-Content -Encoding utf8 "$d\predictions-A.jsonl"
    python -B scorecard.py "$d\public.jsonl" "$d\gold.jsonl" "$d\predictions-A.jsonl"
    python -B benchmark.py "$d\public.jsonl" --arm D_rules | Set-Content -Encoding utf8 "$d\predictions-off.jsonl"
    python -B scorecard.py "$d\public.jsonl" "$d\gold.jsonl" "$d\predictions-off.jsonl"

### Arms and budgets

All arms receive the same frozen alert, as-of boundary and permission to read each of the five sources once. The public file is the same for every arm. One signal read is counted separately. Budget equality means equal access, not always identical actual reads or compute. The one-shot baseline reads everything. Adaptive and deterministic runs may stop early.

| Arm | Selection and decision | Maximum requests per alert |
| --- | --- | ---: |
| A | Deterministic investigation with replay | 0 |
| B | One model diagnosis from all five normalized, aliased sources. Score the proposal exactly as submitted. Only independently verified results can be released. | 1 |
| C | Model-generated hypothesis sets and adaptive reads, verified with replay | 2 |
| D | Same controller as C with replay disabled, including withdrawals | 2 |
| D_rules | Offline removal of replay from A. This measures the deterministic replay contribution only. | 0 |

B, C and D require an explicit provider and an exact `--authorize-provider-attempts` total equal to the file size in cases times the arm cap. No paid or authenticated arm was run in Phase 2A. Do not mix offline fallback, scripted tests and accepted provider responses as evidence of model accuracy. Fix the same model and repeat protocol for C and D. The provider may not support a model seed. Repeated runs should be reported separately.

Each request has a 48,000-byte serialized input cap, a 1,536-token requested output cap, a 128 KiB response limit and a socket timeout of 15 seconds by default. B fails closed on oversized input and never truncates silently. Model configuration, status, revision, returned model when present and token fields are stored per run. A failed B proposal is a missing answer, never a successful abstention. A provider outage in C or D can use labeled policy fallback. The disclosed timing includes validation, model time and verification, plus withdrawal checks for the multi-read investigator. It excludes simulator startup, JSONL loading, grading and rendering. It does not equal production end-to-end latency.

## Scoring definitions

- Every ratio includes numerator, denominator and value. A zero denominator yields null. Binary incident precision, recall and F1 use raw decisions on incident and false-alarm labels. Uncertain truth is excluded from the binary pool. No answer misses a positive and fails exact scoring. Report the no-answer count too.
- Supported verdict requires a correct decision and complete relevant finding proof. Root-cause accuracy requires the correct supported label set and proof on single-cause examples. Exact diagnosis also requires the correct kind. False blame counts cases with any proposed cause set lacking exact support, divided by all cases.
- Multi-cause micro precision, recall and F1 pool factor labels on multi-cause truth or predictions. Overlap earns credit only on multi-cause truth with a supported verdict and complete cause proof. Spurious extra causes are penalized. The exact diagnosis metric separately tests the interaction class.
- Validity counts unique citations per finding or diagnosis present in a read source within the snapshot. Relevance further requires a matching claim and membership in its annotated proof union. Neither validates uncited narrative text. An incomplete subset can have perfect relevance while failing the proof-completeness check.
- Correct abstention requires a supported verdict and no blame on ambiguous or insufficient observations. False alarms and supported joint diagnoses have separate denominators.
- Request totals distinguish provider attempts and scripted calls. Unknown token counts and costs remain null. Known subtotals and missing sample counts are reported. Estimated cost in USD uses operator-supplied input and output rates per million tokens. It omits billing tiers, discounts and unreported fees.
