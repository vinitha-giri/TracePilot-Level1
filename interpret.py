"""Does a record REPORT an observed failure, or only mention one? Rule-based, per clause.

A record is excluded only on a positive cue; unfamiliar wording stays in as a possible failure.
"""
import re

def _c(pattern):
    return re.compile("(?i)" + pattern)

_WORD = r"(time ?outs?|retry|retries|errors?|failures?|fail\w*|outages?|denied|throttl\w*|rate.?limits?|429|5\d\d|expir\w*|unavailab\w*|crash\w*|disk full|out of memory)"
_THING = r"(setting|policy|threshold|handling|handler|budget|alert|rule|runbook|playbook|documentation|guide|training|drill|test|review|meeting|dashboard|template|page|checklist)s?"
# A completed failure verb outweighs hypothetical or topic wording.
HAPPENED = _c(r"\b(failed|failing|rejected|refused|denied|turned down|timed out|crashed|prevented|would not|was not accepted|could not complete)\b")
# Still happening, so history and topic cues do not apply.
ONGOING = _c(r"\b(still|again|currently|now (failing|timing|returning|rejecting|down)|ongoing|keeps? )\b")
CUES = (
    ("hypothetical", _c(r"\bif\b(?! any)|\bwould\b(?! not)|\bmight\b|\bcould (?!not\b)|\bin case\b|\bwhat.if\b|\bsimulat|\brehears|\btabletop\b|\bfor example\b|\be\.g\.|\bshould .{0,30}\b(fail|time)")),
    ("prevented", _c(r"\bto (prevent|avoid)\b|\bbefore\b.{0,40}\b(expir|fail|ran out|run out|fill)\w*|\bahead of\b.{0,30}expir")),
    ("historical_or_resolved", _c(r"\byesterday|\blast (week|month|night|quarter|year|sprint)\b|\bearlier (this|today)\b|\bpreviously (reported|seen|failed)|"
                                  r"\b(was|is|has been|been|now) (resolved|fixed|recovered|restored|mitigated|cleared)\b|^\s*(resolved|recovered)\b|\b(and|then) recovered\b|\bback to normal\b|"
                                  r"\bpost.?mortem\b|\bretrospective\b|\bno longer (occurring|happening|seen|failing)\b|\b(retried|retry) succe\w+|\bsucceeded (on|after) retry")),
    ("mention", _c(_WORD + r"[ -]" + _THING + r"\b|\b" + _THING + r"\b (for|about|on|of|to handle)\b.{0,60}" + _WORD +
                   r"|\b(reviewed|approved|documented|discussed|scheduled a|agenda)\b(?!.{0,40}\b(fail|reject|refus)\w*)")),
    ("warning_only", _c(r"\b(approaching|nearing|close to (the )?(limit|quota)|will (soon )?expire|expires (in|next)|early warning)\b")),
    # Operational telemetry often contains documentation, tests, simulations and
    # prevention messages. These mention failure vocabulary but do not report an
    # observed production event; remove only the matching clause.
    ("non_operational_context", _c(r"\b(chaos exercise|game day|fire drill|tabletop exercise|we pretended|pretend(ed)?|simulated? (failure|outage|incident)|unit tests?|test cases?|test coverage|test for|support macro|runbook|on.call guide|documentation|docs? page|dashboard (now )?(shows|displays)|asked whether|question(ed)? whether|reminder:|expiry reminder|configured to (open|trigger|alert)|increased.{0,45}not (killed|crashed|fail)|renamed (the )?(macro|guide|document)|updated .{0,35} (guide|documentation|runbook)|added .{0,35} (test|tests|unit tests))\b")),
)
QUOTED = _c(r"\b(says?|said|reads?|reading|quot\w+|text|wording|example|docs?|ticket title|asked|typed|searched)\b[^\"'“‘]{0,40}[\"'“‘]([^\"'”’]*\s[^\"'”’]*)[\"'”’]")

def interpret(text: str, level: str = "", component: str = "", others: tuple = ()) -> tuple[str, str]:
    """Return (label, the part of the text that reports something observed)."""
    quoted = QUOTED.search(text)
    if quoted:
        text = text[:quoted.start(2)] + text[quoted.end(2):]
    kept, labels = [], []
    for clause in re.split(r"(?<=[.;!?])\s+|\n|\bbut\b|;", text):
        label = next((name for name, cue in CUES if cue.search(clause)), None)
        if label in ("hypothetical", "mention") and HAPPENED.search(clause):
            label = None
        if label and label != "hypothetical" and ONGOING.search(clause):
            label = None
        lead = clause.strip().lower()
        if not label and (re.search(r"(?i)\bunrelated\b", clause) or
                          any(o != component and re.match(re.escape(o.lower()) + r"\s*(:|reported\b)", lead) for o in others)):
            label = "other_component"
        if label:
            labels.append(label)
        elif clause.strip():
            kept.append(clause)
    if not kept:
        return (labels[0] if labels else "quoted" if quoted else "empty"), ""
    observed = " ".join(kept)
    if quoted and not re.search(r"(?i)fail|error|reject|denied|refus|timed? ?out|unable|cannot|could not", observed):
        return "quoted", ""
    if level.lower() in ("debug", "trace", "info") and not re.search(r"(?i)fail|error|reject|denied|refus|timed? ?out|unable|cannot|could not|unavailable|crash", observed):
        return "informational", ""
    return "reports_failure", observed
