"""Bounded loopback review desk. Only server-held observations can produce a decision."""

import re
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
from secrets import token_hex
from threading import RLock
from time import perf_counter, process_time

from level2.approval.approval_workflow import (
    record_decision,
    review_binding,
    verify_decision_current,
)
from level2.intelligence import analyze, handoff_key
from level2.intelligence.evidence import digest, opaque
from level2.risk.risk_analyzer import assess_recommendations

from .review_pipeline import review_frozen
from .sources import EXAMPLES, citations, example, gallery_sources, withdrawal_refs

STATUS = {"approve": "APPROVED", "reject": "REJECTED", "request_investigation": "INVESTIGATION_REQUESTED"}


class StaleReview(ValueError):
    """Version conflict or expired snapshot. Never auto-retry a decision."""


def require(condition):
    if not condition:
        raise ValueError("Invalid review request")


class Review:
    def __init__(self, key, inputs, removed=()):
        self.key, self.inputs, self.history = key, inputs, []
        self.number = 0
        self.rebuild(set(removed))

    def rebuild(self, removed):
        start, cpu = perf_counter(), process_time()
        data = self.inputs
        options = dict(
            data["options"], investigation_id="inv-" + digest(self.key)[:12], withdraw=sorted(removed)
        )
        if self.number and removed.issuperset(self.removed):
            options["previous"] = self.result["handoff"]
        initial, details = analyze(data["report"], **options)
        index = citations(data)
        catalog = {ref: index[ref] for ref in initial["evidence_refs"]}
        result = review_frozen(initial, details, evidence_catalog=catalog)
        package = result["package"]
        package["diagnosis"] = package["measurements"].pop("diagnosis")
        package["timeline"] = sorted(
            (
                dict(at=row["at"], evidence_ref=ref, source=row["source"], component=row["component"])
                for ref, row in catalog.items()
                if row["at"]
            ),
            key=lambda e: e["at"],
        )
        package["signal"] = data["report"].get("alert") or dict(
            profile=data["report"]["assessment"]["scenario"], as_of=data["report"]["as_of"]
        )
        package.update(
            title=data["title"],
            origin=data["origin"],
            evidence_catalog=catalog,
            investigation_usage=data["investigation_usage"],
            review_number=self.number + 1,
            review_usage=dict(
                elapsed_ms=round(1000 * (perf_counter() - start), 3),
                cpu_ms=round(1000 * (process_time() - cpu), 3),
                peak_bytes=None,
                mode="offline",
                external_calls=0,
                estimated_usd=0,
            ),
        )
        package["limitations"] = [
            "Advice only. No change, deployment or rollback has been run.",
            "Predictions are conditional on the retained inputs. End-to-end recovery is unmeasured.",
            "Risk screening is heuristic. Only dependencies with retained evidence are shown.",
            "Reviewer aliases are self-reported. This local history lasts for the review session.",
        ]
        if any(e["kind"] == "Synthetic" for e in catalog.values()):
            package["limitations"].append("Lab supplements are synthetic and apply only to this example.")
        if self.number:
            for item in self.history:
                if item["current"]:
                    item.update(
                        current=False,
                        invalidated_at=datetime.now(timezone.utc).isoformat(),
                        reason="Evidence or assessment changed. A new decision is required.",
                    )
        self.removed, self.result = removed, result
        self.number += 1
        self.nonce = token_hex(16)

    def current(self):
        return self.history[-1] if self.history and self.history[-1]["current"] else None

    def version(self):
        handoff, assessment = self.result["handoff"], self.result["assessment"]
        handoff_key(handoff)
        binding = review_binding(handoff, assessment)
        return digest([self.nonce, self.number, binding, len(self.history)])

    def refresh_risk(self):
        result = self.result
        catalog = result["package"]["evidence_catalog"]
        if any(
            assess_recommendations(result[prefix + "handoff"], evidence_catalog=catalog)
            != result[prefix + "assessment"]
            for prefix in ("initial_", "")
        ):
            self.rebuild(self.removed)

    def previously_rejected(self):
        binding = review_binding(self.result["handoff"], self.result["assessment"])
        return any(item["action"] == "reject" and item["binding"] == binding for item in self.history)

    def change(self, request):
        if request.get("version") != self.version():
            raise StaleReview()
        op = request["op"]
        if op == "withdraw":
            ref = request["ref"]
            require(ref != "alert" and ref in self.result["package"]["evidence_catalog"])
            # Profile IDs can be masked in the evidence list.
            rows = self.inputs["report"].get("observations", [])
            original = next((r["id"] for r in rows if opaque(r["id"]) == ref), ref)
            self.rebuild(self.removed | {original})
        elif op == "restore":
            require(self.removed)
            self.rebuild(set())
        elif op == "decide":
            if self.current():
                raise StaleReview()
            reviewer = request["reviewer"]
            require(
                isinstance(reviewer, str)
                and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{1,23}", reviewer)
                and reviewer == opaque(reviewer)
            )
            confirmed = request["confirmed"]
            require(isinstance(confirmed, list) and all(isinstance(c, str) for c in confirmed))
            h, risk = self.result["handoff"], self.result["assessment"]
            if request["action"] == "approve":
                require(handoff_key(h) and not self.previously_rejected())
            decision = record_decision(
                h, risk, action=request["action"], reviewer=reviewer, confirmed=confirmed
            )
            self.history.append(dict(decision, current=True, review_number=self.number))

    def snapshot_status(self):
        return STATUS[self.current()["action"]] if self.current() else "OPEN"

    def snapshot(self):
        package = deepcopy(self.result["package"])
        review = package["human_review"]
        package["history"] = deepcopy(self.history)
        current = self.current()
        if current:
            if not verify_decision_current(current, self.result["handoff"], self.result["assessment"]):
                raise StaleReview()
            review.update(
                status=STATUS[current["action"]],
                reviewer=current["reviewer"],
                decision_at=current["decided_at"],
                approval_ready=False,
                can_confirm=False,
                confirmed_preconditions=current["confirmed_preconditions"],
            )
            if current["action"] == "approve":
                review.update(blockers=[])
                package["selected_candidate"]["validation_plan"].update(
                    blockers=[], required_before_approval=False, confirmed_by=current["reviewer"]
                )
        elif self.previously_rejected():
            review.update(can_confirm=False, approval_ready=False)
            review["blockers"].append("This recommendation was previously rejected on the same evidence.")
        return dict(key=self.key, version=self.version(), package=package)


class ReviewDesk:
    """Serialize compare-and-record. An evicted review token can never address a new review."""

    def __init__(self, bundles=(), limit=32):
        self.lock, self.limit = RLock(), limit
        self.inputs, self.reviews = OrderedDict(), OrderedDict()
        self.gallery, self.keys = gallery_sources(bundles)

    def remember(self, key, data):
        with self.lock:
            if key not in self.inputs:
                self.inputs[key] = data
                if len(self.inputs) > self.limit:
                    self.inputs.popitem(last=False)

    def lookup(self, key, resolve):
        if key in self.gallery:
            return self.gallery[key]
        if key.startswith("example/"):
            return example(key.split("/", 1)[1])
        if key in self.inputs:
            return self.inputs[key]
        result = resolve(key) if resolve else None
        if not result:
            raise StaleReview()
        return result

    def handle(self, request, resolve=None):
        require(isinstance(request, dict))
        fields = {
            "open": {"hidden"},
            "withdraw_source": {"hidden"},
            "withdraw": {"version", "ref"},
            "restore": {"version"},
            "export": {"version"},
            "decide": {"version", "action", "reviewer", "confirmed"},
        }
        op, key = request["op"], request["key"]
        require(op in fields and set(request) == {"op", "key"} | fields[op])
        require(isinstance(key, str) and re.fullmatch(r"[a-z]+/[a-zA-Z0-9_-]{1,48}", key))
        with self.lock:
            review = self.reviews.get(key)
            if review:
                review.refresh_risk()
            if op in ("open", "withdraw_source"):
                hidden = request["hidden"]
                require(isinstance(hidden, str) and len(hidden) < 64)
                if op == "withdraw_source" and not review:
                    return {"updated": False}
                data = review.inputs if review else self.lookup(key, resolve)
                removed = set(withdrawal_refs(data, hidden))
                if not review:
                    review = self.reviews[key] = Review(key, data, removed)
                    if len(self.reviews) > self.limit:
                        self.reviews.popitem(last=False)
                elif removed - review.removed:
                    review.rebuild(review.removed | removed)
                if op == "withdraw_source":
                    return {"updated": True}
            elif not review:
                raise StaleReview()
            else:
                review.change(request)
            self.reviews.move_to_end(key)
            snapshot = review.snapshot()
            if op != "export":
                snapshot.update(
                    examples=EXAMPLES,
                    recent=[
                        dict(key=k, title=r.inputs["title"], status=r.snapshot_status())
                        for k, r in reversed(self.reviews.items())
                    ],
                )
            return snapshot
