"""Mechanism-level proposals. Inputs are verified observations, never alert labels."""
from .evidence import digest

# Change, prerequisite, intended effect, outstanding evidence.
PLAYBOOK = {
    "projection_mismatch": ("Align the changed projection with the previous compatible column set.",
                            "Confirm prior output still meets consumer requirements.", "Remove the undefined column reference.", "Transformation semantics and contract tests"),
    "pool_exhaustion": ("Bound concurrent lease demand at the client pool.",
                        "Queueing must fit the request deadline.", "Reduce acquisition waits.", "Lease hold times and queue depth"),
    "connection_failure": ("Limit concurrent session opens and reuse healthy sessions.",
                           "Confirm server session constraints.", "Reduce refused connections.", "Session ownership and server limits"),
    "cpu_saturation": ("Reduce simultaneous CPU-bound work per worker.",
                       "Backlog must tolerate deferral.", "Reduce throttled time.", "Per-task CPU and queue samples"),
    "rate_limiting": ("Pace requests within the provider quota and respect retry guidance.",
                      "Obtain the active quota and idempotency contract.", "Reduce repeat refusals.", "Quota window and retry headers"),
    "api_failure": ("Bound calls to the failing dependency with a circuit breaker.",
                    "Client must support deferred operations.", "Contain repeated failures while the provider recovers.", "Provider availability and retry safety"),
    "authentication": ("Correct the failing caller's identity binding against the provider's accepted identity.",
                       "Verify the intended principal and issuer.", "Restore authenticated requests.", "Redacted identity validation result"),
    "permission": ("Reconcile the denied operation with the approved least-privilege policy.",
                   "Owner must establish that access was intended.", "Resolve authorized access failures.", "Denied operation and policy decision"),
    "network_timeout": ("Reduce transit delay on the timed-out dependency path.",
                        "Confirm a compliant lower-latency route.", "Fit transit within the existing deadline.", "Route-specific timing"),
    "network_latency": ("Prefer a verified lower-latency path to the affected endpoint.",
                        "Establish an equivalent reachable path.", "Reduce request transit time.", "Comparative route timings"),
    "discovery_failure": ("Restore the required healthy endpoint registration.",
                          "Confirm expected service membership.", "Allow dependency resolution.", "Health and registry records"),
    "dependency": ("Isolate the failing dependency with a bounded request queue.",
                   "Verify delayed processing is permitted.", "Limit propagation to callers.", "Request-level dependency traces"),
    "contract": ("Restore the missing required fields in the producer output.",
                 "Confirm field semantics and producer ownership.", "Restore consumer compatibility.", "Producer sample and consumer contract tests"),
    "write_rejection": ("Separate rejected writes for idempotent reconciliation.",
                        "Identify rejected keys and committed records.", "Recover missing records without replaying accepted writes.", "Reject reasons and uniqueness constraints"),
    "overload": ("Bound incoming work at the overloaded consumer.", "Verify buffering capacity.", "Reduce overload.", "Queue timings"),
    "slow_queries": ("Reduce repeated database reads on the slow path.", "Verify redundant accesses.", "Reduce database time.", "Query-level profiles"),
    "loader_failure": ("Isolate failed load partitions from healthy work.", "Verify partition independence.", "Limit backlog growth.", "Load history"),
    "stalled_source": ("Reconcile the publisher checkpoint with unpublished changes.", "Verify offsets.", "Restore publication continuity.", "Offset history"),
}


def candidate(event, strategy, change, prerequisite, effect, needed, *, scope=1, refs=(), target=None):
    target = target or event["component"]
    proof = list(dict.fromkeys([*event["evidence_ids"], *refs]))
    key = [strategy, target, event["at"]]
    validation = dict(method="unvalidated", feasible=False, observed_rows=None, predicted_rows=None,
                      recovered_rows=None, residual_rows=None, integrity="unknown", duplicates=None,
                      unintended=None, healthy_batches=0, regressions=0,
                      remaining=["Effect on delivery is unmeasured."], confidence="none")
    return dict(id=strategy + "-" + digest(key)[:12], strategy=strategy, target=target, change=change,
                justification=event["reason"], preconditions=[prerequisite], assumptions=["Observed constraint persists."],
                expected_effect=effect, limitations=["No quantitative intervention model."], needed=[needed],
                evidence_refs=proof, risk_refs=proof, reversible=None, scope=scope, validation=validation,
                confidence="low", disposition="eligible", rank=None, rationale="Conditional proposal from verified evidence.")


def propose(event):
    for cause in event["causes"]:
        if cause not in PLAYBOOK:
            continue
        target = event.get("producer") if cause == "contract" else None
        yield candidate(event, cause, *PLAYBOOK[cause], target=target)
        if cause == "pool_exhaustion":
            item = candidate(event, "lease_lifetime", "Shorten lease occupancy by releasing idle checkouts.",
                             "Establish idle checkouts in a lease trace.", "Free held leases.", "Checkout and release trace")
            item.update(disposition="investigate", confidence="none",
                        rationale="Saturation alone does not prove idle or leaked leases.")
            yield item
