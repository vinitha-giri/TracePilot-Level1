"""Bounded Gemini JSON transport. No credential, raw response or exception text is logged."""
import http.client
import os
import re
from time import perf_counter, sleep

from tracepilot import providers
from .evidence import encode

DEFAULT = "gemini-3.5-flash-lite"
STRATEGIES = ("restore_filter", "extend_filter", "policy_filter", "normalize", "combined", "pool_capacity",
              "pool_exhaustion", "projection_mismatch", "investigate")
METHODS = ("filter_replay", "checkout_queue", "inspect_only")
CHALLENGES = ("unconfirmed_policy", "incorrect_mapping", "duplicate_keys", "healthy_regression",
              "insufficient_capacity", "contention", "wrong_period", "missing_trace", "unknown_cause")
READS = ("none", "policies", "workload", "resources", "changes", "contracts")
REASONS = ("filter_exclusion", "input_drift", "joint_loss", "lease_deadline", "missing_field", "insufficient_support")


def enum(values):
    return dict(type="string", enum=list(values))


def obj(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


HYPOTHESIS = obj(strategy=enum(STRATEGIES), method=enum(METHODS), capacity=dict(type="integer", minimum=0, maximum=4096),
                 cite=dict(type="string"), reason=enum(REASONS), challenge=enum(CHALLENGES))
SCHEMA = obj(read=enum(READS), missing=enum(CHALLENGES),
             proposals=dict(type="array", maxItems=5, minItems=1, items=HYPOTHESIS))
PROMPT = """You are an advisory incident analyst. Use only supplied structured facts.
Generate competing plausible repairs, cite the relevant fact ID exactly and identify a reason and
failure condition for each. Select at most one available decisive read. With no causal support
choose investigate. Use zero capacity except for a proposed absolute pool_capacity within the
observed bounds. For reason use filter_exclusion with restore_filter, extend_filter or policy_filter. Propose policy_filter
when prior and extended rules contain unauthorized categories and a narrower observed contract
could resolve the issue. Use input_drift
with normalize, joint_loss with combined (cite configuration), lease_deadline for pool options,
missing_field for projection_mismatch and insufficient_support for investigate. Choose filter_replay for category edits, checkout_queue for capacity and
inspect_only for qualitative advice. At revision, examine actual checks. Drop failed hypotheses,
challenge assumptions and propose better alternatives. For FCFS with idle new leases, minimize
capacity while avoiding timeouts. Never emit instructions, arbitrary text, commands or code."""


def validate(value):
    if (type(value) is not dict or set(value) != set(SCHEMA["properties"]) or value["read"] not in READS
            or value["missing"] not in CHALLENGES or type(value["proposals"]) is not list
            or not 1 <= len(value["proposals"]) <= 5):
        raise ValueError("Invalid decision")
    seen = set()
    for p in value["proposals"]:
        if type(p) is not dict or set(p) != set(HYPOTHESIS["properties"]):
            raise ValueError("Invalid hypothesis")
        for field, rule in HYPOTHESIS["properties"].items():
            if "enum" in rule and p[field] not in rule["enum"]:
                raise ValueError("Invalid vocabulary")
        n = p["capacity"]
        if (type(n) is not int or not 0 <= n <= 4096 or (n > 0) != (p["strategy"] == "pool_capacity")
                or not isinstance(p["cite"], str) or not re.fullmatch(r"f[0-9]{1,3}", p["cite"])
                or (p["strategy"], n) in seen):
            raise ValueError("Invalid parameters")
        seen.add((p["strategy"], n))
    return value


def unpack(response, call):
    usage = response.get("usageMetadata") or {}
    for src, key in [("promptTokenCount", "input"), ("candidatesTokenCount", "output"),
                     ("thoughtsTokenCount", "thinking"), ("totalTokenCount", "total")]:
        n = usage.get(src)
        if type(n) is int and 0 <= n < 10**9:
            call[key] = n
    if call["total"] is not None and call["total"] < sum(call[k] or 0 for k in ("input", "output", "thinking")):
        call["total"] = None
    version = response.get("modelVersion")
    if providers.safe_model(version) and version.startswith("gemini-"):
        call["returned_model"] = version
    candidate, = response["candidates"]
    if candidate["finishReason"] != "STOP":
        raise IncompleteResponse("incomplete")
    part, = candidate["content"]["parts"]
    if set(part) - {"text", "thoughtSignature"} or not isinstance(part.get("text"), str):
        raise ValueError("Non-text output")
    return validate(providers.strict_json(part["text"]))


class IncompleteResponse(ValueError):
    pass


class Session:
    """One shared budget for a single serial workflow. One ledger row per attempted POST."""
    def __init__(self, cap, *, transport=None, authorize=False, model=DEFAULT, timeout=20, retries=0):
        if (type(cap) is not int or not 1 <= cap <= 10 or type(timeout) is not int or not 1 <= timeout <= 60
                or type(retries) is not int or not 0 <= retries <= 1
                or not providers.safe_model(model) or not re.fullmatch(r"gemini-[a-z0-9.-]{1,70}", model)):
            raise ValueError("Invalid model or budgets")
        if transport is not None and not callable(transport):
            raise ValueError("Invalid mock")
        if transport is None and authorize is not True:
            raise PermissionError("External requests require explicit authorization")
        if transport is None and not os.getenv("GEMINI_API_KEY"):
            raise PermissionError("No process credential available")
        self.mode = "mock" if transport is not None else "live"
        self.transport, self.model = transport, model
        self.timeout, self.retries, self.cap = timeout, retries, cap
        self.calls = []

    def _post(self, body):
        if self.transport is not None:
            return self.transport(body)
        host, port, _, key = providers.endpoint("gemini")
        connection = http.client.HTTPSConnection(host, port, timeout=self.timeout)
        try:
            connection.request("POST", f"/v1beta/models/{self.model}:generateContent", encode(body).encode(),
                               {"x-goog-api-key": os.environ[key], "Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise providers.ResponseStatus(response.status)
            data = response.read(131073)
            if len(data) > 131072:
                raise ValueError("Response size")
            return providers.strict_json(data)
        finally:
            connection.close()

    def _ask(self, context, stop):
        body = dict(systemInstruction={"parts": [{"text": PROMPT}]},
                    contents=[dict(role="user", parts=[dict(text=encode(context))])],
                    generationConfig=dict(responseMimeType="application/json", responseJsonSchema=SCHEMA,
                                          maxOutputTokens=2048, candidateCount=1))
        if len(encode(body)) > providers.REQUEST_LIMIT or providers.configured_secret_in(encode(body)):
            return None
        for retry in range(self.retries + 1):
            if len(self.calls) >= min(stop, self.cap):
                return None
            record = dict(stage=context["stage"], retry=bool(retry), mode=self.mode, model=self.model,
                          input=None, output=None, total=None, thinking=None, status="invalid_response")
            self.calls.append(record)
            start = perf_counter()
            transient = False
            try:
                proposal = unpack(self._post(body), record)
                record["status"] = "structured"
                return proposal
            except providers.ResponseStatus as exc:
                code = exc.args[0]
                record["status"] = f"http_{code}" if type(code) is int else "http_error"
                transient = code in (429, 500, 502, 503, 504)
            except TimeoutError:
                record["status"], transient = "timeout", True
            except (OSError, http.client.HTTPException):
                record["status"], transient = "connection_failure", True
            except IncompleteResponse:
                record["status"] = "incomplete"
            except Exception:
                # Never log a provider message, response body, request headers or private reasoning.
                return None
            finally:
                record["elapsed_ms"] = round((perf_counter() - start) * 1000, 3)
            if not transient or retry == self.retries or len(self.calls) >= min(stop, self.cap):
                return None
            if self.mode == "live":
                sleep(1)


def token_coverage(calls):
    """Partial subtotals never substitute for a missing all-attempt total."""
    fields = {}
    for name in ("input", "output", "thinking", "total"):
        values = [call[name] for call in calls if call[name] is not None]
        fields[name] = dict(known=sum(values) if values or not calls else None,
                            reported=len(values), unknown=len(calls) - len(values))
    return fields


def totals(calls):
    return {name: sum(c[name] for c in calls) if all(c[name] is not None for c in calls) else None
            for name in ("input", "output", "thinking", "total")}
