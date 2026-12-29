"""Generate a self-contained local human-review dashboard (no server required)."""
from __future__ import annotations
import json, sys
from pathlib import Path


def render_dashboard(package: dict) -> str:
    # Safe JSON embedding: prevent a data value from closing the script element.
    data = json.dumps(package, ensure_ascii=True, separators=(",", ":"))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TracePilot — Human Approval Review</title><style>
:root{color-scheme:dark;--bg:#0b1220;--panel:#131e30;--line:#29384d;--muted:#a8b5c7;--text:#edf3fb;--blue:#7db4ff;--red:#ff8585;--green:#70d6a2;--amber:#ffd17c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,Segoe UI,sans-serif}main{max-width:1100px;margin:auto;padding:28px 18px 70px}.top{display:flex;justify-content:space-between;gap:16px;align-items:center;flex-wrap:wrap}.pill{border:1px solid var(--line);border-radius:99px;padding:5px 12px;color:var(--amber)}h1{font-size:26px;margin:6px 0}h2{font-size:19px;margin:0 0 10px}h3{font-size:16px;margin:18px 0 6px}.muted{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin:18px 0}.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin:12px 0}.tag{display:inline-block;padding:3px 9px;border-radius:99px;background:#25334a;margin:2px 4px 2px 0;font-size:12px}.risk{color:var(--amber)}.danger{color:var(--red)}.good{color:var(--green)}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0a101b;padding:12px;border-radius:9px;color:#d7e3f3}button,input,textarea{font:inherit;border-radius:9px;border:1px solid var(--line);padding:10px;background:#0d1727;color:var(--text)}input,textarea{width:100%}textarea{min-height:90px}button{cursor:pointer;font-weight:650}button:disabled{opacity:.4;cursor:not-allowed}.approve{border-color:#287d58;color:var(--green)}.reject{border-color:#914747;color:var(--red)}.request{border-color:#80652e;color:var(--amber)}.actions{display:flex;gap:9px;flex-wrap:wrap;margin-top:12px}.notice{border-left:4px solid var(--green);padding:10px 14px;background:#10251f;border-radius:8px}.candidate{border-top:1px solid var(--line);padding-top:12px;margin-top:12px}.small{font-size:13px}.hidden{display:none}</style></head><body><main>
<div class="top"><div><div class="muted">TRACEPILOT · LEVEL 2</div><h1>Human remediation review</h1><div class="muted" id="incident"></div></div><div class="pill">PENDING HUMAN REVIEW</div></div>
<div class="notice"><strong>Read-only boundary:</strong> this dashboard creates a local decision draft only. The trusted Python workflow must verify and record it. It cannot apply code, configuration, database or infrastructure changes. Approval does not execute remediation.</div>
<div class="grid" id="summary"></div><section class="card"><h2>Incident contradictions</h2><div id="contradictions"></div></section>
<section class="card"><h2>Selected recommendation</h2><div id="selected"></div></section>
<section class="card"><h2>Candidate assessments</h2><div id="candidates"></div></section>
<section class="card"><h2>Human decision</h2><label class="small" for="reviewer">Reviewer identity</label><input id="reviewer" autocomplete="off" placeholder="Name / engineering identity"><p><label class="small" for="comments">Review comments</label></p><textarea id="comments" placeholder="Reason, conditions, or further evidence required"></textarea>
<div class="actions"><button class="approve" id="approve">Approve recommendation</button><button class="reject" id="reject">Reject recommendation</button><button class="request" id="request">Request further investigation</button></div><div id="preconditions"></div><p class="muted small" id="status">No decision draft generated.</p><button id="download" disabled>Download decision JSON draft</button></section>
<section class="card"><h2>Decision binding</h2><pre id="binding"></pre></section>
</main><script>
const P=__PACKAGE__;
const el=(id)=>document.getElementById(id);
function add(parent,tag,txt,cls){const n=document.createElement(tag);n.textContent=txt;if(cls)n.className=cls;parent.appendChild(n);return n;}
const b=P.binding;el('incident').textContent=`Incident ${b.incident_id} · Investigation ${b.investigation_id}`;
for(const [k,v] of Object.entries({'Domain':P.incident.domain,'Severity':P.incident.severity,'Diagnosis confidence':P.incident.diagnosis_confidence,'Candidates':P.candidates.length})) {const d=add(el('summary'),'div','', 'card');add(d,'div',k,'muted small');add(d,'strong',String(v));}
el('binding').textContent=JSON.stringify(b,null,2);
const contradictions=P.incident.contradictions||[];
if(contradictions.length){add(el('contradictions'),'p','Conflicting findings are unresolved. The system will not choose which observation is correct. Reconcile the source, scope and chronology before reconsidering remediation.','danger');for(const item of contradictions)add(el('contradictions'),'p',item,'small');}
else {add(el('contradictions'),'p','No contradictions were declared in the supplied investigation handoff.','muted small');}
if(!P.human_review.approval_ready&&!P.human_review.can_confirm){el('approve').disabled=true;add(el('selected'),'p','Approval is blocked until all mandatory review requirements are satisfied.','danger');for(const blocker of (P.human_review.blockers||[]))add(el('selected'),'p',`BLOCKER: ${blocker}`,'danger');}else if(!P.human_review.approval_ready&&P.human_review.can_confirm){add(el('selected'),'p','The candidate is otherwise eligible. Confirm every listed precondition below before generating an approval decision draft.','risk');}if(P.selected_candidate){const c=P.selected_candidate.recommendation;add(el('selected'),'h3',c.strategy);add(el('selected'),'p',c.change);add(el('selected'),'p',c.justification,'muted');add(el('selected'),'span',`Rank ${c.rank} · ${c.confidence} confidence · ${P.selected_candidate.risk_assessment.risk_level} risk`,'tag');}
else {add(el('selected'),'p','No selected candidate. The planner abstained; approval is unavailable.','danger');el('approve').disabled=true;}
for(const item of P.candidates){const c=item.recommendation,r=item.risk_assessment,box=add(el('candidates'),'div','','candidate');add(box,'h3',`${c.id} · ${c.strategy}`);add(box,'p',`${c.target}: ${c.change}`);add(box,'span',`${c.disposition} · rank ${c.rank??'unranked'} · Risk ${r.risk_level} · ${r.confidence} confidence`,'tag');add(box,'p',c.rationale,'muted');add(box,'h3','Risk factors');for(const f of r.factors)add(box,'p',`${f.code} [${f.level}]: ${f.reason}`,'small');add(box,'h3','Downstream impact');for(const d of item.downstream_impact.downstream_components)add(box,'p',`${d.component} (depth ${d.depth})`,'small');if(!item.downstream_impact.downstream_components.length)add(box,'p',item.downstream_impact.unresolved.join(' '),'muted small');add(box,'h3','Validation and rollback');add(box,'p',`Validation blockers: ${item.validation_plan.blockers.join(' | ')||'None identified by planner fields'}`,'small');add(box,'p',`Rollback: ${item.rollback_plan.status} — ${item.rollback_plan.summary}`,'small');}
const preconditions=(P.selected_candidate?.recommendation?.preconditions)||[];
if(preconditions.length){add(el('preconditions'),'h3','Human precondition confirmation');add(el('preconditions'),'p','Confirm each statement only after independently checking it. These confirmations are recorded in the decision draft; TracePilot does not perform the checks.','muted small');preconditions.forEach((item,i)=>{const row=add(el('preconditions'),'label','', 'small');row.style.display='block';row.style.margin='8px 0';const input=document.createElement('input');input.type='checkbox';input.id=`precondition-${i}`;input.style.width='auto';input.style.marginRight='8px';row.appendChild(input);row.appendChild(document.createTextNode(item));});}
let decision=null;
function choose(action){
 const reviewer=el('reviewer').value.trim();
 if(!reviewer){el('status').textContent='Enter reviewer identity first.';return;}
 if(action==='approve'&&!P.human_review.approval_ready&&!P.human_review.can_confirm){
  el('status').textContent='Approval is blocked. Check the independent risk assessment and validation requirements.';return;
 }
 if(action==='approve'&&!P.selected_candidate){el('status').textContent='Cannot approve: no selected candidate.';return;}
 if(action==='approve'&&(P.selected_candidate.recommendation.disposition!=='eligible'||P.selected_candidate.recommendation.rank!==1)){
  el('status').textContent='Cannot approve: selected candidate is not eligible rank 1.';return;
 }
 if(action==='approve'&&P.selected_candidate.risk_assessment.disqualify_recommendation){
  el('status').textContent='Cannot approve: independent risk review disqualified this candidate.';return;
 }
 if(action==='approve'&&(P.recommendation_state.abstention||P.candidates.filter(x=>x.recommendation.rank===1).length!==1)){
  el('status').textContent='Cannot approve: exactly one evidence-backed rank-1 recommendation is required.';return;
 }
 const confirmed=preconditions.filter((item,i)=>el(`precondition-${i}`)?.checked);
 if(action==='approve'&&confirmed.length!==preconditions.length){
  el('status').textContent='Confirm every listed precondition after independent verification, or do not approve.';return;
 }
 const assessmentVersion=P.assessment_version||'risk-assessment/1.0';
 // P.binding includes handoff_digest; the backend compares this complete binding.
 const binding={...b,selected_id:P.recommendation_state.selected_id,assessment_version:assessmentVersion,assessment_digest:P.assessment_digest};
 decision={package_version:P.package_version,binding,selected_id:P.recommendation_state.selected_id,evidence_refs:P.incident.evidence_refs||[],confirmed_preconditions:action==='approve'?confirmed:[],assessment_version:assessmentVersion,assessment_digest:P.assessment_digest,action,reviewer,comments:el('comments').value,decided_at:new Date().toISOString(),decision_status:'DRAFT_NOT_VERIFIED',execution_authorized:false,remediation_executed:false,writes_performed:false};
 el('status').textContent=`Decision draft generated locally: ${action}. It has not been verified or recorded by the Python approval workflow. No remediation was executed.`;
 el('download').disabled=false;
}
el('approve').onclick=()=>choose('approve');el('reject').onclick=()=>choose('reject');el('request').onclick=()=>choose('request_investigation');
el('download').onclick=()=>{if(!decision)return;const blob=new Blob([JSON.stringify(decision,null,2)],{type:'application/json'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`${b.incident_id}-human-decision.json`;a.click();URL.revokeObjectURL(a.href);};
</script></body></html>'''.replace("__PACKAGE__", data)


def write_dashboard(package: dict, output_path: str) -> str:
    Path(output_path).write_text(render_dashboard(package), encoding="utf-8")
    return output_path


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m level2.approval.dashboard package.json dashboard.html")
    package = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    write_dashboard(package, sys.argv[2])
    print(f"Wrote local review dashboard: {sys.argv[2]}")
