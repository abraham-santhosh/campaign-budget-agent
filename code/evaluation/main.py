"""Audit the serialized CSV against case evidence and the recorded tool calls."""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path
CODE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CODE))
from evidence import Store,csv_rows,observations

def check(r,row,trace,store):
    errors=[]
    def verify(condition,issue):
        if not condition:errors.append(issue)
    p=store.retrieve(r)
    verify(trace["evidence"]==json.loads(json.dumps(p)),"trace differs from as-of retrieval")
    plan={k:json.loads(v) if k.endswith("_json") else float(v) if k=="unallocated_budget_usd" else v for k,v in row.items()}
    verify(trace["decision"]==plan,"trace/CSV mismatch")
    refs={v["source_id"] for v in plan["evidence_refs_json"]}
    scopes={s["scope_id"]:s for s in p["scopes"]}
    ds={d["delivery_id"]:d for d in p["deliveries"]}
    metrics={m["delivery_id"]:m for m in plan["decision_metrics_json"]}
    verify(set(metrics)==set(ds),"delivery coverage")
    verify(r["campaign_id"] in refs,"missing brief citation")
    scope_spend=Counter(); seen=set()
    for did,m in metrics.items():
        d=ds[did];out,sec,lim=observations(r,p,d)
        verify(did in refs and d["scope_id"] in refs,"missing delivery or scope citation")
        verify(m["ad_variant_id"]==d["ad_id"] and m["scope"]["scope_id"]==d["scope_id"],"attribution")
        verify(m["spend_usd"]==d["spend_usd"] and m["qualifying_outcomes"]==out.get("count"),"qualifying event/spend")
        if out:verify(out["report_id"] in refs,"outcome citation")
        if sec:verify(sec["report_id"] in refs,"secondary citation")
        n,b=sec.get("numerator"),sec.get("denominator")
        secondary=m["secondary"]
        if b and n is not None:
            rate=100*n/b
            verify(abs(secondary["value"]-rate)<.00001,"secondary rate")
            if secondary["status"]=="confirmed":
                passed=rate<=float(r["secondary_limit_pct"]) if r["secondary_operator"]=="<=" else rate>=float(r["secondary_limit_pct"])
                verify(secondary["meets_limit"]==passed,"secondary operator")
        if r["objective"]=="cost_per_outcome" and out.get("count"):
            verify(abs(m["primary"]["value"]-d["spend_usd"]/out["count"])<.0001,"primary cost")
    for a in plan["allocations_json"]:
        sid=a["scope"]["scope_id"]; aid=a["ad_variant_id"]; amount=a["allocation_usd"]
        verify((sid,aid) not in seen and amount>0,"duplicate/nonpositive allocation")
        seen.add((sid,aid));scope_spend[sid]+=amount
        verify(scopes[sid]["eligible"] and p["ads"][aid]["ad_source"]=="campaign" and p["ads"][aid]["campaign_id"]==r["campaign_id"],"ineligible buy")
        rec=[m for m in metrics.values() if m["scope"]["scope_id"]==sid and m["ad_variant_id"]==aid]
        verify(any(m["secondary"]["meets_limit"] is True and (m["qualifying_outcomes"] or 0)>0 for m in rec),"unsupported funded outcome or guardrail")
        limits=[l for l in p["ad_limits"] if (l["scope_id"],l["ad_id"])==(sid,aid)]
        if limits:
            lim=max(limits,key=lambda l:(l["effective_on"],l["reported_on"],int(l["limit_id"].split("_")[-1])))
            verify(lim["max_spend_usd"] is None or amount<=lim["max_spend_usd"]+.00001,"ad cap")
    for s,amount in scope_spend.items():
        cap=scopes[s]["max_spend_usd"]
        verify(cap is None or amount<=cap+.00001,"shared scope cap")
    bal=plan["unallocated_budget_usd"]
    verify(bal>=0 and abs(sum(scope_spend.values())+bal-float(r["budget_usd"]))<.001,"budget balance")
    designs={a["comparison_id"] for a in p["ab_tests"] if len({v["arm_id"] for v in p["ab_tests"] if v["comparison_id"]==a["comparison_id"]})>1}
    verify(designs=={v["comparison_id"] for v in plan["comparisons_json"] if v["status"]=="analyzed"},"completed comparison coverage")
    for c in plan["comparisons_json"]:
        if c["status"]=="analyzed":
            design=[a for a in p["ab_tests"] if a["comparison_id"]==c["comparison_id"]]
            verify(set(c["arms"])=={a["arm_id"] for a in design},"arm coverage")
            for arm in c["arm_results"]:
                ids=arm["delivery_ids"]
                verify(all(any(a["delivery_id"]==i and a["arm_id"]==arm["arm_id"] for a in design) for i in ids),"arm assignment")
                verify(abs(sum(ds[i]["spend_usd"] for i in ids)-arm["spend_usd"])<.01,"arm spend")
                if arm["qualifying_outcomes"] is not None:
                    verify(sum(metrics[i]["qualifying_outcomes"] for i in ids)==arm["qualifying_outcomes"],"arm outcomes")
        else:
            verify(len(c["arms"])==2 and c["varied"] and c["held_fixed"] and r["secondary_metric"] in c["decision_rule"],"proposed design")
            if "estimated_cost_usd" in c:
                verify(c["fits_budget"]==(c["estimated_cost_usd"]<=bal),"test feasibility")
    inspections={s["m"]["ad_variant_id"] for s in trace["inspection_and_ranking"] if s["picture"]["reference"]}
    for v in plan["creative_recommendations_json"]:
        verify(v["ad_variant_id"] in inspections and v["ad_variant_id"] in refs,"creative evidence")
    return errors,f"{len(ds)} deliveries, {len(designs)} completed comparisons, {len(seen)} bookings, USD {bal:g} held."

def allocation(row):
    return sorted((v["scope"]["scope_id"],v["ad_variant_id"],round(float(v["allocation_usd"]),2)) for v in json.loads(row["allocations_json"]))

def evaluate(data,output,folder,sample=None):
    store=Store(data);req=csv_rows(data/"marketing_requests.csv");pred=csv_rows(output)
    with (data/"output.csv").open(encoding="utf-8-sig",newline="") as f:header=next(csv.reader(f))
    if not pred or list(pred[0])!=header:raise ValueError("unexpected CSV header")
    with (folder/"traces.jsonl").open(encoding="utf8") as f:traces=[json.loads(l) for l in f]
    ids=[r["case_id"] for r in req]
    if len(set(ids))!=len(ids) or ids!=[r["case_id"] for r in pred] or ids!=[r["case_id"] for r in traces]:raise ValueError("coverage or ordering mismatch")
    lines=[];passed=0
    for r,row,t in zip(req,pred,traces):
        err,detail=check(r,row,t,store);passed+=not err
        lines.append(f"| {r['case_id']} | {'FAIL' if err else 'PASS'} | {', '.join(err) if err else detail} |")
    report=f"# Campaign evaluator\n\n{passed}/{len(req)} passed the implemented evidence, arithmetic, comparison and feasibility checks. A pass is an internal consistency verdict. Semantic creative fit, causal interpretation, optimality and all free-text terms require additional judgment.\n\n"
    if sample:
        expected={r["case_id"]:r for r in csv_rows(data/"sample_output.csv")}
        actual=csv_rows(sample);wrong=[r["case_id"] for r in actual if allocation(r)!=allocation(expected[r["case_id"]])]
        report+=f"Worked examples: {len(actual)-len(wrong)}/{len(expected)} exact allocation matches (scope, ad and amount, independent of ordering). Mismatches: {', '.join(wrong) or 'none'}. This comparison does not score prose.\n\n"
    (folder/"evaluation.md").write_text(report+"| Case | Verdict | Result |\n|---|---|---|\n"+"\n".join(lines)+"\n",encoding="utf8")
    print(report)
    return passed==len(req)

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--sample",type=Path);a.add_argument("--data",type=Path,default=CODE.parent/"dataset")
    a.add_argument("--output",type=Path,default=CODE.parent/"output.csv");a.add_argument("--evaluation",type=Path,default=CODE/"evaluation")
    args=a.parse_args()
    raise SystemExit(0 if evaluate(args.data,args.output,args.evaluation,args.sample) else 1)

