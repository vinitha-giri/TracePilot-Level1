"""Clause-level failure semantics: WHAT failed (entity) combined with HOW it failed (state).

Vocabulary is general operations language, never component, table or incident names.
entity + state in one clause = mechanism (3); a self-explanatory state alone = indicative (2).
"""
import re

_C = {
 "schema_or_data_contract": (r"column|field|attribute|property|header|schema|contract|payload key",
     r"no longer|missing|absent|disappear|dropp|remov|renam|unrecognis|unrecogniz|unexpected|changed (its )?type|mismatch", None),
 "authentication_permissions_connectivity": (r"role|account|principal|identity|token|certificate|login|credential|bucket|permission|secret|key",
     r"refus|reject|denied|expired|revoked|lacks?\b|not (allowed|permitted|authori)|no right|invalid", r"forbidden|unauthori[sz]ed"),
 "api_or_dependency": (r"api|gateway|partner|vendor|carrier|endpoint|provider|webhook|request|call",
     r"throttl|slow down|back(ing)? off|quota|allowance used|too many|bounced|unavailable|bad gateway", r"throttl|too many requests|rate.?limit"),
 "database_connectivity": (r"database|postgres\w*|mysql|oracle|sql server|replica|primary|\bdb\b|jdbc|session pool",
     r"timed? ?out|timeout|unable to (reach|connect|open)|could not (reach|connect|open)|cannot (reach|connect)|refus|unreachable|never completed|reset|exhaust", None),
 "infrastructure_or_configuration": (r"memory|heap|disk|volume|storage space|cpu|node|pod|container|worker|host|dns|config\w*",
     r"exceed|ran out|out of|kill|exhaust|full\b|evict|misconfig|invalid|crashloop|cannot resolve", r"out ?of ?memory|oom.?kill"),
 "data_quality": (r"rows?|records?|values?|entries|shipments?|orders?|file",
     r"blank|empty|twice|duplicat|garbled|negative|impossible|out of range|malformed|corrupt|nulls?\b", None),
 "data_pipeline": (r"\bdag\b|job|task|schedule|workflow|sensor|batch|run\b|pipeline",
     r"never (started|ran)|still waiting|did not (start|run)|stuck|hung|missed|skipped|not triggered|stall|blocked behind", None),
 "framework_or_application_code": (r"\w*error\b|exception|function|method|release|build|process|service",
     r"unhandled|traceback|stack trace|assertion|core dump|segfault", r"(type|key|attribute|index|value)error\b|nonetype|null ?pointer|nullreference"),
 "gcp_service": (r"bigquery|pub/?sub|cloud (storage|run|sql|functions)|dataflow|gcp|google cloud",
     r"internal error|unavailable|outage|degraded|backend error", None),
 "sql_or_transformation": (r"query|sql|model|transformation|statement|aggregation|join",
     r"divid\w* by (a )?zero|syntax|ambiguous|failed (because|to compile)|cannot be resolved|invalid", None),
}
CONCEPTS = {d: tuple(re.compile("(?i)" + p) if p else None for p in v) for d, v in _C.items()}
REASSURING = re.compile(r"(?i)\bno (\w+ )?(pressure|errors?|issues?|problems?|failures?)\b|plenty of|\bnot (throttled|affected|failing|full)\b")

def concept_signals(text: str) -> dict:
    out = {}
    for clause in re.split(r"[.;!?\n]+", text):
        if REASSURING.search(clause):
            continue
        for domain, (entity, state, alone) in CONCEPTS.items():
            found = state.search(clause)
            # The entity must be a different piece of text from the state.
            strength = 3 if found and entity.search(clause[:found.start()] + " " + clause[found.end():]) else 2 if alone and alone.search(clause) else 0
            if strength:
                out[domain] = max(strength, out.get(domain, 0))
    return out

# Wording that reports intended or harmless activity. Clauses like this carry no failure signal.
ROUTINE = re.compile(r"(?i)\b(as (planned|expected|designed|intended)|planned|routine|intentional(ly)?|documentation|"
                     r"scheduled (maintenance|scale.?down|rotation|cleanup)|within (quota|limits?|threshold|normal)|nothing)\b")

def adverse_text(text: str) -> str:
    return ". ".join(c for c in re.split(r"[.;!?\n]+", text) if not ROUTINE.search(c))

# A mechanism word is not a failure. A diagnosis also needs a log stating an adverse effect.
FAILED = re.compile(r"(?i)fail|\berror\b|\w+error\b|exception|reject|refus|denied|forbidden|unable|could not|cannot|timed? ?out|timeout|"
                    r"throttl|too many|unavailable|unhandled|expired|ran out|out of (memory|space)|exceed|stuck|stall|crash|never|no longer|"
                    r"\blacks?\b|not found|missing|mismatch|slow down|back(ing)? off|\b(401|403|429|5\d\d)\b|blank|negative|twice|syntax|divides? by|missed")
