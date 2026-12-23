"""Reproducible benchmark for TracePilot's synthetic streaming detector.

This is a controlled simulator check, NOT an independent production accuracy claim.
"""
from __future__ import annotations
import json
from telemetry_runtime import SyntheticTelemetryStream, MultiSignalAnomalyDetector, SCHEMAS

def evaluate(samples_per_scenario: int = 20) -> dict:
    detector=MultiSignalAnomalyDetector(); totals={"tp":0,"fp":0,"tn":0,"fn":0}; per={}
    for scenario in SCHEMAS:
        stream=SyntheticTelemetryStream(); counts={"tp":0,"fp":0,"tn":0,"fn":0}
        for _ in range(samples_per_scenario):
            payload=stream.next(scenario)
            actual=payload["point"]["sequence"]>4
            predicted=detector.detect(payload)["detected"]
            key=("tp" if actual and predicted else "fn" if actual else "fp" if predicted else "tn")
            counts[key]+=1; totals[key]+=1
        precision=counts["tp"]/max(1,counts["tp"]+counts["fp"])
        recall=counts["tp"]/max(1,counts["tp"]+counts["fn"])
        per[scenario]={**counts,"precision":round(precision,4),"recall":round(recall,4)}
    precision=totals["tp"]/max(1,totals["tp"]+totals["fp"])
    recall=totals["tp"]/max(1,totals["tp"]+totals["fn"])
    specificity=totals["tn"]/max(1,totals["tn"]+totals["fp"])
    return {"benchmark":"TracePilot synthetic streaming detector benchmark",
      "scope":"Controlled generated telemetry only; not production or independent holdout data",
      "samples":sum(totals.values()),"confusion":totals,"precision":round(precision,4),
      "recall":round(recall,4),"specificity":round(specificity,4),"per_scenario":per}

if __name__=="__main__": print(json.dumps(evaluate(),indent=2))
