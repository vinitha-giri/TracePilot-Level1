"""Bounded, closed-vocabulary proposals. All conclusions remain subject to verification."""
from tracepilot.providers import invoke, manifest, request, settings

REVISION = "compose-4"
SYSTEM = """Investigate confirmed lag. Return only JSON of the form
{"hypotheses":[{"factors":["..."],"expected_observation":"...","next_tool":"...",
"cited_ids":["..."],"counterevidence":[]}, ...]}.
Generate 2 to 4 distinct explanations, ranked most likely first. Compose each from one
mechanism or the joint pair in predictions. Split a plus-separated key into its factors.
For each choose an available discriminating next_tool and its expected_observation from
predictions. Use the first tool to advance the investigation. cited_ids must equal the
observation context IDs, which establish the symptom, not proof. Counterevidence must
equal the union of against IDs for the chosen factors. Place contradicted proposals
last and never lead with one. Revise the previous ranking using new observations.
Use unclassified to seek missing observations outside the current mechanisms.
It cannot establish a new cause. Do not include any prose or other fields."""

PREDICTIONS = {
    "configuration": {"runs": "changed_filter_empty", "changes": "revised_allowlist"},
    "input_shift": {"runs": "changed_inputs_empty", "changes": "stable_allowlist"},
    "contract": {"runs": "failed_update", "contracts": "required_field_removed"},
    "refusal": {"runs": "refused_request"},
    "configuration+input_shift": {"runs": "both_changed_empty", "changes": "revised_allowlist"},
    # Exploration only. Extending this table does not grant verification authority.
    "throughput": {"runs": "unexpected_yield", "changes": "test_eligibility"},
    "unclassified": {"runs": "unexplained_transition", "contracts": "check_compatibility",
                     "changes": "check_rule_history"},
}


def candidates(facts,remaining):
    for name,predictions in PREDICTIONS.items():
        against=list(dict.fromkeys(i for factor in name.split("+")
                                   for i in facts["against"].get(factor,[])))
        for tool,expected in predictions.items():
            if tool in remaining:
                yield dict(hypothesis_id=name, expected_observation=expected,
                           next_tool=tool,cited_ids=facts["cited_ids"],counterevidence=against)


def validate(plan,options,legacy=False):
    if not isinstance(plan,dict) or set(plan)!={"hypotheses"}:
        return None
    items=plan["hypotheses"]
    if not isinstance(items,list) or not 2 <= len(items) <= 4:
        return None
    result=[]
    for item in items:
        if not isinstance(item,dict):
            return None
        if "factors" in item:
            if set(item)!={"factors","next_tool","cited_ids","expected_observation","counterevidence"}:
                return None
            item=item.copy()
            factors=item.pop("factors")
            if not isinstance(factors,list) or not 1 <= len(factors) <= 2 or any(
                    not isinstance(f,str) or f not in PREDICTIONS or "+" in f for f in factors):
                return None
            item["hypothesis_id"]="+".join(sorted(factors))
        elif not legacy:
            return None
        if item not in options:
            return None
        result.append(item)
    if len({item["hypothesis_id"] for item in result}) != len(items):
        return None
    flags=[bool(item["counterevidence"]) for item in result]
    return result if flags==sorted(flags) and not flags[0] else None


class Planner:
    def __init__(self, mode="offline", *, transport=None, limit=2, retry=False):
        if (mode=="stub") != (transport is not None):
            raise ValueError("Injected transports require explicit stub mode")
        if type(limit) is not int or not 1 <= limit <= 2:
            raise ValueError("At most two attempts")
        self.mode=mode
        self.transport=transport
        self.limit=limit
        self.retry=retry
        self.skip=None
        self.model=settings(mode)
        self.calls=[]
        self.decisions=[]
        self.aliases={}

    def choose(self, facts, remaining, default):
        options=list(candidates(facts,remaining))
        ordered=sorted(options,key=lambda h:(bool(h["counterevidence"]),h["next_tool"]!=default))
        baseline={}
        for h in ordered:
            baseline.setdefault(h["hypothesis_id"],h)
        ranked=list(baseline.values())[:4]
        tool,by=default,"policy"
        if self.mode!="offline" and len(remaining)>1 and len(ranked)>=2:
            if self.skip or (self.calls and self.calls[-1]["status"]!="accepted"):
                by="fallback"
            elif len(self.calls)<self.limit:
                response=self.ask(facts,remaining)
                if response:
                    tool,proposals=response
                    ranked=proposals or ranked
                    by="stub" if self.mode=="stub" else "provider"
                    if not proposals:
                        by+=" source only"
                else:
                    by="fallback"
        previous = self.decisions[-1]["hypotheses"][0]["hypothesis_id"] if self.decisions else None
        leader = ranked[0]["hypothesis_id"]
        counter = list(dict.fromkeys(i for f in (previous or "").split("+")
                                     for i in facts["against"].get(f, [])))
        reason = {"runs": "Distinguish failure, blocking and reduced output on the path.",
                  "changes": "Check the applicable rule against observed inputs and counts.",
                  "contracts": "Test for a required field missing at the failure time."}[tool]
        revision = dict(previous=previous, current=leader, counterevidence=counter,
                        change=("initial" if not previous else "retained" if previous == leader
                                else "contradicted" if counter else "reordered"))
        self.decisions.append(dict(by=by, tool=tool, hypotheses=ranked, reason=reason, revision=revision))
        return tool,by

    def ask(self,facts,remaining):
        # Ephemeral references prevent recognition of stable lab hashes across alerts.
        def alias(i):
            return self.aliases.setdefault(i,"R"+str(len(self.aliases)+1))
        def remap(h,fn):
            return dict(h,cited_ids=[fn(i) for i in h["cited_ids"]],
                        counterevidence=[fn(i) for i in h["counterevidence"]])
        obs=dict(facts,cited_ids=[alias(i) for i in facts["cited_ids"]],
                 against={k:[alias(i) for i in v] for k,v in facts["against"].items()})
        previous=self.decisions[-1]["hypotheses"] if self.decisions else []
        context=dict(observations=obs,remaining=remaining,
                     predictions={k:{t:v for t,v in m.items() if t in remaining}
                                  for k,m in PREDICTIONS.items() if set(m).intersection(remaining)},
                     previous=[remap(h,alias) for h in previous])
        options=list(candidates(obs,remaining))
        if self.mode=="stub":
            # Legacy fixture helpers consume complete examples. Providers never see them.
            context["options"]=options
        def accept(plan,call):
            items=validate(plan,options,legacy=self.mode=="stub")
            if items:
                tool=items[0]["next_tool"]
                reverse={v:k for k,v in self.aliases.items()}
                call.update(tool=tool,kind="ranking")
                return tool,[remap(h,reverse.__getitem__) for h in items]
            if self.mode=="local":
                checks={"runs":"flow","contracts":"schema","changes":"configuration"}
                for tool in remaining:
                    if plan=={"tool":tool,"check":checks[tool]}:
                        call.update(tool=tool,kind="source_only")
                        return tool,None
        return invoke(self,context,SYSTEM,accept,request,self.retry)

    def summary(self):
        summary=manifest(self)
        summary.update(prompt_revision=REVISION,decisions=self.decisions,
                       fallback=any(d["by"]=="fallback" for d in self.decisions),
                       system_prompt=SYSTEM if self.calls else None)
        return summary
