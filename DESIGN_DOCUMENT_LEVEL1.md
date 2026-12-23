# TracePilot — Level 1 Design Document

## 1. Objective and boundaries
TracePilot is a read-only incident intelligence prototype. It accepts abnormal signals,
checks whether a threshold breach exists, gathers available evidence, compares candidate
failure explanations, and emits a diagnosis with provenance and uncertainty. It is an
advisor: it does not restart services, deploy code, alter configuration, change access,
or write to investigated systems. Human approval is outside the automated investigation
path and remains mandatory for any later remediation process.

## 2. Architecture
The solution has two investigation paths sharing the same Operations Center. The original
scenario workflow demonstrates multi-stage detection and deterministic verification over
three reproducible synthetic service scenarios. The generic bundle workflow accepts a
portable JSON incident package and normalises logs, metrics, changes, commits, tickets,
health records and traces. Both are visible from the dashboard; the generic workflow uses
the same `investigate_bundle()` function as the command-line interface.

Generic flow: incident signal and timestamp → threshold check → input validation and
normalisation → secret masking and untrusted-text flagging → evidence grouping by component
→ pre-alert evidence selection → candidate hypothesis scoring → dependency traversal for
possible downstream impact → confidence/abstention decision → JSON and human-readable
result. Dependency edges describe possible blast radius, not causal proof.

## 3. Evidence and diagnosis policy
Each accepted observation is assigned a deterministic content-derived evidence identifier.
The result lists source, type, component, timestamp, sanitised description and tags. The
investigator prioritises observations at or before the incident detection time; late records
are not treated as causal precursors. Candidate components are ranked using evidence types
and weights. A probable root-cause location requires multiple pre-alert records, at least
two evidence types, a specific failure signal and separation from alternatives. Otherwise the result
is inconclusive and missing evidence is listed. The confidence score is a heuristic, not a
calibrated probability. Correlation does not establish causality; the report explicitly
requires engineer validation of the causal mechanism.

## 4. Extensibility and failure classes
The generic investigator maps evidence text to candidate domains without relying on incident
IDs or a lookup table of expected answers. Its taxonomy includes data pipeline, schema or
data contract, SQL or transformation, GCP service, authentication/permissions, database connectivity,
infrastructure/configuration, API/dependency, data quality, and framework/application-code
issues. New source types can be normalised into the bundle's `sources` object; new domain
patterns can be added to the taxonomy and evaluated with unseen fixtures. Classification is
candidate evidence, not an assertion that every class is comprehensively solved. Weak or
ambiguous evidence leads to `INCONCLUSIVE`.

## 5. Safety, privacy and security
The generic investigator performs no network calls, subprocess execution or target writes.
The dashboard analysis endpoint accepts only a bounded JSON request for local analysis;
it does not persist the bundle. All other POST paths are rejected and PUT/PATCH/DELETE
are rejected. The dashboard should be bound to loopback unless an operator deliberately
configures a protected deployment. Log, ticket and commit content is untrusted data and
instruction-like phrases are flagged rather than executed. Common credential and email
patterns are masked before they enter the evidence report. This masking is defence-in-depth,
not a guarantee that every possible secret format is detected; operators must keep raw
sensitive data out of submitted bundles.

## 6. Reproducibility, evaluation and limits
Run `py -B -m unittest discover -v` for the automated suite. Run the CLI example with
`py -B generic_investigator.py examples/generic_sql_incident.json`, or launch the dashboard
with `py ops_center.py` and use the Generic incident investigation panel. The bundled data
and benchmark are synthetic. Test success verifies software behaviour on those tests; it
does not establish real-world accuracy or hidden-incident performance. Live telemetry,
logs, traces, repository history, cloud configuration and ticket adapters must be configured
and validated separately as read-only integrations before describing them as live sources.

## 7. Classification, confidence and abstention (current behaviour)
- Domains are matched per record: a named mechanism (for example HTTP 403, missing column) outranks indicative or topic words. The primary domain comes from the leading component only; others are listed as secondary.
- Change records never set a domain or prove cause. They appear as possible triggers, labelled temporal correlation.
- Repeated messages add no weight. SQL comments and text after an injected instruction are ignored as signals.
- PROBABLE_RCA needs two record types, a specific signal, a clear domain, separation from other components and no healthy observation contradicting it. Otherwise INCONCLUSIVE.
- Confidence is an uncalibrated additive heuristic with its factors shown, capped at 85 (59 when abstaining).

Limits: English keyword patterns; no statistical time-series analysis; healthy statements are recognised by wording; "two record types" does not prove independent sources; downstream impact is a candidate list from supplied topology. Analysis is of local JSON bundles, not live GCP, database or API connections.

## 8. Temporal rules and privacy
- Event time (`event_time`, else `timestamp`) orders evidence; `observed_at` is kept separately. A record with only observation time, observed before its event, or more than 2 hours before detection is listed but not used.
- Record types count together only within 30 minutes of the main signal. Earlier changes are possible triggers and add no score or confidence.
- Operations Center: readings behind a VERIFIED cause must be within 120 s; unassessed causes are named.
- Masking: email, international and labelled phone numbers, SSN format, labelled Aadhaar/PAN/passport/account numbers, Luhn-valid grouped cards, credentials. Names, addresses, unlabelled local numbers and free-form IDs are not detected.
- Recognition of unfamiliar wording is weak; see `GENERALISATION_RESULTS.md`. Time windows are engineering judgements, not calibrated.

## 9. Failure semantics and approval package
`concepts.py` reads each clause for what failed and how, alongside the earlier patterns. Routine or planned wording gives no signal, and a diagnosis needs a log stating an adverse effect. Changes are annotated as same-topic or unrelated, never as causes. Rejected evidence is listed with reasons. `approval_package.py` renders JSON and Markdown with approval PENDING. No AI model is used at run time. Known weakness: a harmless sentence that mentions a failure word can still be diagnosed (`GENERALISATION_RESULTS.md`).
