# TracePilot recommendation 1.0

This is an advisory handoff from intelligence to independent risk and human review. No change has been executed. Keep the Level 1 report alongside the handoff for evidence lookup, timeline and diagnostic detail. Never treat a selection as permission to act.

## Consumer guide

1. Validate each object against [Draft 2020-12](recommendation.schema.json). All properties are required. Objects are closed. No optional keys in 1.0. Use empty arrays for empty collections and JSON null only where permitted. Missing measurements are null, never implied zero. The schema defines exact types, lengths, enums and ranges. Reject unknown major versions.
2. Resolve evidence_refs against the frozen investigation and supplemental observations. Each finding names a component and mechanism. Relationships link source to target. Contributors may be conditional even when verified_causes is empty. Contradictions, missing evidence, limitations and uncertainty are text arrays. Domain and severity follow the source vocabulary or "unknown".
3. Require unique candidate IDs within a revision. Only an eligible candidate at rank 1 matching selected_id can advance to independent review. Null selected_id requires a nonempty abstention. Never advance diagnostic comparisons, rejected proposals or investigation requests. Null rank means unranked. Scope counts distinct proposed edits. Reversible is null without independent evidence. Risk references identify evidence to inspect, never risk ratings.
4. Optionally pass a separate object matching #/$defs/risk_feedback back to the planner. Copy snapshot_id and the initial revision as base_revision. Include one decision per assessed candidate, with candidate_id, effect ("downgrade" or "disqualify") and an opaque assessment_ref. Send the complete set together against the original output. Recompute from the same frozen inputs. Never mutate the original JSON. Stale or unknown references must fail closed. Feedback can only restrict selection. No feedback means no risk review supplied.
5. Bind each human review to (incident_id, investigation_id, recommendation_id, snapshot_id, revision, selected_id) and your own current assessment version. Compare all fields against the latest trusted planner output. Invalidate prior decisions on any change, withdrawal or abstention. Store review state separately. No execution after human approval.

The recommendation ID is stable within an investigation. Snapshot IDs identify input content. Revision is the lowercase SHA-256 hex digest of the entire handoff except revision and usage, encoded as Python JSON with sort_keys=True, separators=(",", ":"), ensure_ascii=True and UTF-8. These are change detectors, not authentication. Use a trusted channel. withdrawn_refs names removed sources or records and invalidated_ids names prior proposals no longer supported.

## Measurements

Validation method distinguishes direct observations, historical replay, simulated intervention, analytical estimate, unvalidated advice and unsupported interventions. Feasible describes model availability. Row counts are integers per evaluated batch. Recovery is predicted minus observed and may be negative. Residual is the nonnegative shortfall from the reference output. Remaining conditions can exist even at zero shortfall. Duplicates count excess accepted identities, unintended counts accepted rows outside policy. Healthy batches and regressions count tested and changed historical batches. Integrity pass applies only to tested constraints. Unknown means no complete check. Never infer correctness from throughput.

Confidence levels none, low, medium and high express qualitative evidence strength separately for diagnosis, action and simulation. They are not probabilities. Decisions record bounded observable steps. Usage covers this planning pass only. Reads count extra source calls, model attempts count requests including failures, tokens are total reported tokens, external calls count outbound requests, elapsed and process CPU times are milliseconds and peak allocated memory is bytes. Null means unavailable.

[Seven synthetic wire examples](examples/) illustrate the interface, including withdrawal of the first proposal. Example identifiers and usage are illustrative. Validate from the repository root with Python 3.13 and jsonschema 4.18+ installed.

```powershell
py -3.13 -B -c "import json,pathlib,jsonschema as j; p=pathlib.Path('level2/contracts'); s=json.loads((p/'recommendation.schema.json').read_bytes()); j.Draft202012Validator.check_schema(s); [j.validate(json.loads(f.read_bytes()),s) for f in (p/'examples').glob('*.json')]"
```
