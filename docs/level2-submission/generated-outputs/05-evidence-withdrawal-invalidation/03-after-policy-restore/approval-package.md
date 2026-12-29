# TracePilot approval package — masked-a5136edfaa5a

> ADVISORY ONLY. Human approval is required. Approval records a decision; it does not execute remediation.

## Incident

- Summary: Direct lag is 15 min. The last write was at 11:45 UTC.
- Domain: Pipeline
- Severity: medium
- Diagnosis confidence: low
- Evidence references: E-1e92e4b6ab29, E-1eb9ca157609, E-2bb19a4161cd, E-4b60db0cd5c4, E-4e05daf00d4b, E-e3f04c8f3309, alert, region-policy

## Contradictory findings

- No contradictions were declared in the handoff.

## Recommendation

- Selected candidate: `combined-8299be330e87`
- Strategy: combined
- Target: normalize
- Proposed change: Canonicalize region aliases and restore the previous rule. Use the rule from E-4b60db0cd5c4. Apply only equivalences in region-policy to this input.
- Rationale: Preferred after evidence and integrity checks. Residual 0 rows, integrity pass, scope 2. Independent downgrade applied.

## Candidate historical_input-da6ce9f2c0bc

- Disposition/rank: diagnostic / None
- Target and strategy: normalize / historical_input
- Proposed change: Compare historical input under the current filter.
- Reason: Diagnostic control only. Cannot replace the affected batch.
- Expected effect: Isolate input sensitivity.
- Validation: historical_replay · Integrity unknown · Regressions 0
- Risk: HIGH (confidence: LOW)
- Supporting evidence: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert
- Risk references: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert

### Risk factors
- INTEGRITY_UNKNOWN [MEDIUM]: Data integrity is not demonstrated as passing by the supplied validation result.
- REVERSIBILITY_UNKNOWN [MEDIUM]: Reversibility has not been independently established.
- UNVERIFIED_ASSUMPTIONS [MEDIUM]: The candidate depends on assumptions that require independent verification.
- MISSING_PRECONDITIONS_OR_EVIDENCE [MEDIUM]: The planner lists additional information needed before acting.
- REVIEW_DIMENSION_DATA_INTEGRITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence

### Downstream impact
- Status: PARTIAL
- shipment_view (depth 1; evidence: E-1eb9ca157609)
- Observed rows 0 · Predicted rows 35 · Duplicates None · Unintended None
- Assumptions: Observed constraint persists.
- Preconditions: Hold the current rule fixed.
- Needed: Producer intent
- Limitations: Historical data is not a repair.
- Untested or remaining: Current input remains unchanged.

### Validation plan
- 1. Confirm the approved change scope and preconditions — Every listed precondition is independently verified and the change scope matches the reviewed candidate.
- 2. Review the planner's validation basis — The historical_replay result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.
- 3. Observe service and data health after any separately authorized change — Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.
- 4. Compare post-change behaviour with the pre-change baseline — The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.
- BLOCKER: The proposed change is unvalidated or unsupported; define a safe validation method before any operational change.
- BLOCKER: Data integrity is not recorded as passing in the planner handoff.
- BLOCKER: A supported intervention without conflicting evidence is required.
- BLOCKER: Resolve before review: Producer intent
- BLOCKER: Verify precondition: Hold the current rule fixed.

### Rollback plan
- Status: UNKNOWN
- Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff.
- Prerequisite: Capture and verify the exact current configuration/state before any change.
- Prerequisite: Identify a tested restoration artifact and its owner.
- Prerequisite: Confirm whether data or external side effects can be reversed.
- Suggested triggers: A required validation criterion fails.
- Suggested triggers: A new integrity, availability or security regression appears.
- Suggested triggers: The observed blast radius exceeds the reviewed scope.
- Recovery steps: Stop further rollout through the separately authorized operational process.
- Recovery steps: Have the system owner restore the verified pre-change state, if a tested restoration path exists.
- Recovery steps: Re-check service health, data integrity and downstream dependencies.
- Recovery steps: Record the outcome and preserve evidence for follow-up investigation.
- Limitations: No previous state, backup, snapshot, command or exact restoration value was inferred.
- Limitations: A rollback may not undo irreversible data or external side effects.

## Candidate restore_filter-1dc9c259e946

- Disposition/rank: eligible / 2
- Target and strategy: normalize / restore_filter
- Proposed change: Restore the previous region allowlist. Use the rule from E-4b60db0cd5c4.
- Reason: Compared with combined, larger residual shortfall. Independent downgrade applied.
- Expected effect: Restore permitted output without accepting invalid records.
- Validation: simulated · Integrity pass · Regressions 0
- Risk: HIGH (confidence: LOW)
- Supporting evidence: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy
- Risk references: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy

### Risk factors
- NON_PRODUCTION_VALIDATION [MEDIUM]: Validation is analytical or simulated; production behaviour remains unproven.
- REVERSIBILITY_UNKNOWN [MEDIUM]: Reversibility has not been independently established.
- UNVERIFIED_ASSUMPTIONS [MEDIUM]: The candidate depends on assumptions that require independent verification.
- REVIEW_DIMENSION_DATA_INTEGRITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence

### Downstream impact
- Status: PARTIAL
- shipment_view (depth 1; evidence: E-1eb9ca157609)
- Observed rows 0 · Predicted rows 85 · Duplicates 0 · Unintended 0
- Assumptions: Other pipeline stages remain unchanged.
- Preconditions: Confirm intended policy and batch identity.
- Limitations: Throughput and sampled key checks cannot establish business correctness or downstream delivery.
- Limitations: Conditional attribution. Independent operational cause remains unresolved.
- Untested or remaining: End-to-end delivery and other fields remain untested.
- Untested or remaining: 35 rows below the historical output.

### Validation plan
- 1. Confirm the approved change scope and preconditions — Every listed precondition is independently verified and the change scope matches the reviewed candidate.
- 2. Review the planner's validation basis — The simulated result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.
- 3. Observe service and data health after any separately authorized change — Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.
- 4. Compare post-change behaviour with the pre-change baseline — The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.
- BLOCKER: Verify precondition: Confirm intended policy and batch identity.

### Rollback plan
- Status: UNKNOWN
- Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff.
- Prerequisite: Capture and verify the exact current configuration/state before any change.
- Prerequisite: Identify a tested restoration artifact and its owner.
- Prerequisite: Confirm whether data or external side effects can be reversed.
- Suggested triggers: A required validation criterion fails.
- Suggested triggers: A new integrity, availability or security regression appears.
- Suggested triggers: The observed blast radius exceeds the reviewed scope.
- Recovery steps: Stop further rollout through the separately authorized operational process.
- Recovery steps: Have the system owner restore the verified pre-change state, if a tested restoration path exists.
- Recovery steps: Re-check service health, data integrity and downstream dependencies.
- Recovery steps: Record the outcome and preserve evidence for follow-up investigation.
- Limitations: No previous state, backup, snapshot, command or exact restoration value was inferred.
- Limitations: A rollback may not undo irreversible data or external side effects.

## Candidate extend_filter-bb712251db81

- Disposition/rank: investigate / None
- Target and strategy: normalize / extend_filter
- Proposed change: Admit the observed permitted region values missing from the rule.
- Reason: Confirm all categories in the proposed rule before review.
- Expected effect: Restore permitted output without accepting invalid records.
- Validation: simulated · Integrity pass · Regressions 0
- Risk: HIGH (confidence: LOW)
- Supporting evidence: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy
- Risk references: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy

### Risk factors
- NON_PRODUCTION_VALIDATION [MEDIUM]: Validation is analytical or simulated; production behaviour remains unproven.
- REVERSIBILITY_UNKNOWN [MEDIUM]: Reversibility has not been independently established.
- UNVERIFIED_ASSUMPTIONS [MEDIUM]: The candidate depends on assumptions that require independent verification.
- MISSING_PRECONDITIONS_OR_EVIDENCE [MEDIUM]: The planner lists additional information needed before acting.
- REVIEW_DIMENSION_DATA_INTEGRITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence

### Downstream impact
- Status: PARTIAL
- shipment_view (depth 1; evidence: E-1eb9ca157609)
- Observed rows 0 · Predicted rows 85 · Duplicates 0 · Unintended 0
- Assumptions: Other pipeline stages remain unchanged.
- Preconditions: Confirm intended policy and batch identity.
- Needed: Policy for additional allowlist categories
- Limitations: Throughput and sampled key checks cannot establish business correctness or downstream delivery.
- Limitations: The rule includes categories outside the supplied policy. Check future input.
- Untested or remaining: End-to-end delivery and other fields remain untested.
- Untested or remaining: 35 rows below the historical output.

### Validation plan
- 1. Confirm the approved change scope and preconditions — Every listed precondition is independently verified and the change scope matches the reviewed candidate.
- 2. Review the planner's validation basis — The simulated result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.
- 3. Observe service and data health after any separately authorized change — Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.
- 4. Compare post-change behaviour with the pre-change baseline — The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.
- BLOCKER: A supported intervention without conflicting evidence is required.
- BLOCKER: Resolve before review: Policy for additional allowlist categories
- BLOCKER: Verify precondition: Confirm intended policy and batch identity.

### Rollback plan
- Status: UNKNOWN
- Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff.
- Prerequisite: Capture and verify the exact current configuration/state before any change.
- Prerequisite: Identify a tested restoration artifact and its owner.
- Prerequisite: Confirm whether data or external side effects can be reversed.
- Suggested triggers: A required validation criterion fails.
- Suggested triggers: A new integrity, availability or security regression appears.
- Suggested triggers: The observed blast radius exceeds the reviewed scope.
- Recovery steps: Stop further rollout through the separately authorized operational process.
- Recovery steps: Have the system owner restore the verified pre-change state, if a tested restoration path exists.
- Recovery steps: Re-check service health, data integrity and downstream dependencies.
- Recovery steps: Record the outcome and preserve evidence for follow-up investigation.
- Limitations: No previous state, backup, snapshot, command or exact restoration value was inferred.
- Limitations: A rollback may not undo irreversible data or external side effects.

## Candidate normalize-9b416d1d1343

- Disposition/rank: rejected / None
- Target and strategy: normalize / normalize
- Proposed change: Canonicalize observed region aliases using the cited contract. Apply only equivalences in region-policy to this input.
- Reason: Integrity pass, healthy regressions 1, net rows +35.
- Expected effect: Restore permitted output without accepting invalid records.
- Validation: simulated · Integrity pass · Regressions 1
- Risk: CRITICAL (confidence: LOW)
- Supporting evidence: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy
- Risk references: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy

### Risk factors
- NON_PRODUCTION_VALIDATION [MEDIUM]: Validation is analytical or simulated; production behaviour remains unproven.
- OBSERVED_REGRESSION [CRITICAL]: The supplied replay reports one or more regressions.
- REVERSIBILITY_UNKNOWN [MEDIUM]: Reversibility has not been independently established.
- UNVERIFIED_ASSUMPTIONS [MEDIUM]: The candidate depends on assumptions that require independent verification.
- MISSING_PRECONDITIONS_OR_EVIDENCE [MEDIUM]: The planner lists additional information needed before acting.
- REVIEW_DIMENSION_DATA_INTEGRITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence
- REVIEW_DIMENSION_SECURITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence

### Downstream impact
- Status: PARTIAL
- shipment_view (depth 1; evidence: E-1eb9ca157609)
- Observed rows 0 · Predicted rows 35 · Duplicates 0 · Unintended 0
- Assumptions: Other pipeline stages remain unchanged.
- Preconditions: Confirm intended policy and batch identity.
- Needed: Policy for additional allowlist categories
- Limitations: Throughput and sampled key checks cannot establish business correctness or downstream delivery.
- Limitations: The rule includes categories outside the supplied policy. Check future input.
- Untested or remaining: End-to-end delivery and other fields remain untested.
- Untested or remaining: 85 rows below the historical output.
- Untested or remaining: A healthy batch would change accepted categories or values.

### Validation plan
- 1. Confirm the approved change scope and preconditions — Every listed precondition is independently verified and the change scope matches the reviewed candidate.
- 2. Review the planner's validation basis — The simulated result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.
- 3. Observe service and data health after any separately authorized change — Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.
- 4. Compare post-change behaviour with the pre-change baseline — The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.
- BLOCKER: Regression checks are missing or an integrity regression was detected.
- BLOCKER: A supported intervention without conflicting evidence is required.
- BLOCKER: Resolve before review: Policy for additional allowlist categories
- BLOCKER: Verify precondition: Confirm intended policy and batch identity.

### Rollback plan
- Status: UNKNOWN
- Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff.
- Prerequisite: Capture and verify the exact current configuration/state before any change.
- Prerequisite: Identify a tested restoration artifact and its owner.
- Prerequisite: Confirm whether data or external side effects can be reversed.
- Suggested triggers: A required validation criterion fails.
- Suggested triggers: A new integrity, availability or security regression appears.
- Suggested triggers: The observed blast radius exceeds the reviewed scope.
- Recovery steps: Stop further rollout through the separately authorized operational process.
- Recovery steps: Have the system owner restore the verified pre-change state, if a tested restoration path exists.
- Recovery steps: Re-check service health, data integrity and downstream dependencies.
- Recovery steps: Record the outcome and preserve evidence for follow-up investigation.
- Limitations: No previous state, backup, snapshot, command or exact restoration value was inferred.
- Limitations: A rollback may not undo irreversible data or external side effects.

## Candidate combined-8299be330e87

- Disposition/rank: eligible / 1
- Target and strategy: normalize / combined
- Proposed change: Canonicalize region aliases and restore the previous rule. Use the rule from E-4b60db0cd5c4. Apply only equivalences in region-policy to this input.
- Reason: Preferred after evidence and integrity checks. Residual 0 rows, integrity pass, scope 2. Independent downgrade applied.
- Expected effect: Restore permitted output without accepting invalid records.
- Validation: simulated · Integrity pass · Regressions 0
- Risk: HIGH (confidence: LOW)
- Supporting evidence: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy
- Risk references: E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert, region-policy

### Risk factors
- NON_PRODUCTION_VALIDATION [MEDIUM]: Validation is analytical or simulated; production behaviour remains unproven.
- REVERSIBILITY_UNKNOWN [MEDIUM]: Reversibility has not been independently established.
- MULTI_EDIT_SCOPE [MEDIUM]: The candidate contains multiple proposed edits.
- UNVERIFIED_ASSUMPTIONS [MEDIUM]: The candidate depends on assumptions that require independent verification.
- REVIEW_DIMENSION_DATA_INTEGRITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence
- REVIEW_DIMENSION_SECURITY [REVIEW]: candidate wording indicates a possible exposure; confirm against source evidence

### Downstream impact
- Status: PARTIAL
- shipment_view (depth 1; evidence: E-1eb9ca157609)
- Observed rows 0 · Predicted rows 120 · Duplicates 0 · Unintended 0
- Assumptions: Other pipeline stages remain unchanged.
- Preconditions: Confirm intended policy and batch identity.
- Limitations: Throughput and sampled key checks cannot establish business correctness or downstream delivery.
- Limitations: Conditional attribution. Independent operational cause remains unresolved.
- Untested or remaining: End-to-end delivery and other fields remain untested.

### Validation plan
- 1. Confirm the approved change scope and preconditions — Every listed precondition is independently verified and the change scope matches the reviewed candidate.
- 2. Review the planner's validation basis — The simulated result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.
- 3. Observe service and data health after any separately authorized change — Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.
- 4. Compare post-change behaviour with the pre-change baseline — The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.
- BLOCKER: Verify precondition: Confirm intended policy and batch identity.

### Rollback plan
- Status: UNKNOWN
- Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff.
- Prerequisite: Capture and verify the exact current configuration/state before any change.
- Prerequisite: Identify a tested restoration artifact and its owner.
- Prerequisite: Confirm whether data or external side effects can be reversed.
- Suggested triggers: A required validation criterion fails.
- Suggested triggers: A new integrity, availability or security regression appears.
- Suggested triggers: The observed blast radius exceeds the reviewed scope.
- Recovery steps: Stop further rollout through the separately authorized operational process.
- Recovery steps: Have the system owner restore the verified pre-change state, if a tested restoration path exists.
- Recovery steps: Re-check service health, data integrity and downstream dependencies.
- Recovery steps: Record the outcome and preserve evidence for follow-up investigation.
- Limitations: No previous state, backup, snapshot, command or exact restoration value was inferred.
- Limitations: A rollback may not undo irreversible data or external side effects.

## Human review

- Required: Yes
- Status: PENDING_VALIDATION
- Approval ready: False
- BLOCKER: Verify precondition: Confirm intended policy and batch identity.
- Approve / Reject / Request further investigation: human decision only.

## Safety boundary

- No code, configuration, database or infrastructure changes were performed.
- No remediation is executed after approval.
- All uncertain or unresolved evidence must be reviewed by the responsible engineer.

## Review record
- Source: Synthetic lab · Joint contributors
- Signal: {"at": "2026-12-17T12:00:00Z", "comparator": "\>=", "metric": "reported_lag_minutes", "observed": 15, "target": "shipment_view", "threshold": 15}
- Recommendation confidence: low
- Revision: 6fc828d6b24e64e3468359c8ce58cc79c96eb356a6f8520b0ef6e3a75c95be79
- Risk assessment: 104914968cea6b41ad24f634730c87d9299f41273dd3cfad839802e1baf06648
- contributors: normalize / input_shift · E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert
- contributors: normalize / configuration · E-4e05daf00d4b, E-2bb19a4161cd, E-4b60db0cd5c4, E-1e92e4b6ab29, E-1eb9ca157609, E-e3f04c8f3309, alert
- Invalidated · 2026-12-28T17:08:25.237917+00:00 · demo-reviewer-1 · approve
- Reviewed revision: 6fc828d6b24e64e3468359c8ce58cc79c96eb356a6f8520b0ef6e3a75c95be79
- Reviewed evidence: E-1e92e4b6ab29, E-1eb9ca157609, E-2bb19a4161cd, E-4b60db0cd5c4, E-4e05daf00d4b, E-e3f04c8f3309, alert, region-policy
- Confirmed: Confirm intended policy and batch identity.

## Limitations and missing evidence
- Advice only. No change, deployment or rollback has been run.
- Predictions are conditional on the retained inputs. End-to-end recovery is unmeasured.
- Risk screening is heuristic. Only dependencies with retained evidence are shown.
- Reviewer aliases are self-reported. This local history lasts for the review session.
- Lab supplements are synthetic and apply only to this example.
- Obtain independent evidence of intended values, filter policy and downstream delivery before assigning a unique operational cause.
- Simulation confidence covers counts under fixed input and rules. Business semantics depend on independent policy evidence.
- The initiating cause is unresolved. Medium action confidence is conditional on the supplied policy, tested identities and healthy history.
- Integrity or intervention effect remains unverified for some alternatives.

## Diagnostic hypotheses
- input_shift · supported · Support \['E-4e05daf00d4b', 'E-2bb19a4161cd', 'E-4b60db0cd5c4', 'E-1e92e4b6ab29', 'E-1eb9ca157609'\] · Counterevidence \[\]
- configuration · supported · Support \['E-4e05daf00d4b', 'E-2bb19a4161cd', 'E-4b60db0cd5c4', 'E-1e92e4b6ab29', 'E-1eb9ca157609'\] · Counterevidence \[\]
- refusal · open · Support \[\] · Counterevidence \[\]
- throughput · open · Support \[\] · Counterevidence \[\]
- contract · weakened · Support \[\] · Counterevidence \['E-2bb19a4161cd'\]
- 2026-12-17T11:46:00Z · contributing · normalize · input_shift, configuration

## Incident timeline
- 2026-12-17T11:42:00Z · normalize · changes · E-4b60db0cd5c4
- 2026-12-17T11:45:00Z · normalize · lineage · E-1eb9ca157609
- 2026-12-17T11:45:00Z · normalize · runs · E-4e05daf00d4b
- 2026-12-17T11:45:45Z · normalize · changes · E-1e92e4b6ab29
- 2026-12-17T11:46:00Z · normalize · runs · E-2bb19a4161cd
- 2026-12-17T12:00:00Z · shipment_view · metrics · E-e3f04c8f3309
- 2026-12-17T12:00:00Z · shipment_view · alert · alert

## Investigation and validation
- Recomputed incident and causal support from retained Level 1 observations.
- Contributing at 2026-12-17T11:46:00Z on normalize input_shift, configuration
- Verified previous/current input by previous/current filter \[\[120, 35\], \[85, 0\]\].
- Selected combined-8299be330e87 for independent review only.
- Revised selection combined-8299be330e87
- E-1e92e4b6ab29 · Observed · changes · normalize · 2026-12-17T11:45:45Z · {"allowed": \["SG", "IND"\], "field": "region"}
- E-1eb9ca157609 · Observed · lineage · normalize · 2026-12-17T11:45:00Z · {"downstream": "shipment_view"}
- E-2bb19a4161cd · Observed · runs · normalize · 2026-12-17T11:46:00Z · {"rows_in": 120, "rows_out": 0, "outcome": "success", "dimensions": {"region": {"IN": 85, "SGP": 35}}}
- E-4b60db0cd5c4 · Observed · changes · normalize · 2026-12-17T11:42:00Z · {"allowed": \["IN", "SG"\], "field": "region"}
- E-4e05daf00d4b · Observed · runs · normalize · 2026-12-17T11:45:00Z · {"rows_in": 120, "rows_out": 120, "outcome": "success", "dimensions": {"region": {"IN": 85, "SG": 35}}}
- E-e3f04c8f3309 · Observed · metrics · shipment_view · 2026-12-17T12:00:00Z · {"last_write_utc": "2026-12-17T11:45:00Z"}
- alert · Observed · alert · shipment_view · 2026-12-17T12:00:00Z · {"observed": 15, "threshold": 15, "metric": "reported_lag_minutes", "comparator": "\>="}
- region-policy · Synthetic · policy · normalize · No timestamp · {"run_id": "E-2bb19a4161cd", "field": "region", "permitted": \["IN", "SG"\], "aliases": {"SGP": "SG"}, "identities": 120}

## Resource usage
- Investigation usage: Not recorded
- Planning usage: cpu_ms = 0.0, elapsed_ms = 1.0285, evidence_reads = 0, external_calls = 0, model_attempts = 0, peak_bytes = unknown, tokens = 0
- Review usage: elapsed_ms = 3.975, cpu_ms = 0.0, peak_bytes = unknown, mode = offline, external_calls = 0, estimated_usd = 0
- Review timing includes planning. No additional provider requests were made for the decision.