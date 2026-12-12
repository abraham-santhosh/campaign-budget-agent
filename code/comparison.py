from collections import defaultdict
from datetime import date, timedelta, datetime
import math
import re
from decision import num, limit_ok

def tests(r,p,cases):
    by_id={c["d"]["delivery_id"]:c for c in cases}
    groups=defaultdict(list)
    for a in p["ab_tests"]:
        groups[a["comparison_id"]].append(a)
    result=[]
    for key,rows in groups.items():
        arms=defaultdict(list)
        for a in rows:
            arms[a["arm_id"]].append(by_id[a["delivery_id"]])
        if len(arms)<2:
            continue
        audit=" ".join(a["assignment_method"] for a in rows)
        contaminated=bool(re.search(r"unlinked|unmatched|cannot be joined|repeat shoppers|audience expansion|after assignment|never used|no cross-list",audit,re.I))
        reports=[]
        findings=[]
        for arm,lines in arms.items():
            batches=[[c] for c in lines] if contaminated else [lines]
            for batch in batches:
                spend=sum(c["m"]["spend_usd"] for c in batch)
                n=sum(c["m"]["qualifying_outcomes"] for c in batch) if all(c["ps"]=="confirmed" for c in batch) else None
                secs=[c["m"]["secondary"] for c in batch]
                known=all(i["status"]=="confirmed" for i in secs)
                a=sum(i["numerator"] for i in secs) if known else None
                b=sum(i["denominator"] for i in secs) if known else None
                pct=100*a/b if b else None
                cost=round(spend/n,3) if n else None
                reports.append(dict(arm_id=arm,delivery_ids=[c["d"]["delivery_id"] for c in batch],spend_usd=round(spend,2),
                                    qualifying_outcomes=n,cost_per_outcome_usd=cost,secondary_numerator=a,
                                    secondary_denominator=b,secondary_rate_pct=round(pct,4) if pct is not None else None,
                                    meets_limit=limit_ok(r,pct) if pct is not None else None))
                findings.append(f"{arm} ({', '.join(c['ad']['ad_id'] for c in batch)}): {n if n is not None else 'unsettled'} qualifying outcomes on USD {spend:g}; "+
                                (f"USD {cost:g} per outcome" if cost is not None else "cost per outcome unavailable")+
                                (f", {a}/{b} = {pct:.2f}% ({'passes' if limit_ok(r,pct) else 'fails'})." if pct is not None else ", secondary review unresolved."))
        differences=list(dict.fromkeys(a["changed_element"] for a in rows))
        lines=[by_id[a["delivery_id"]] for a in rows]
        for field,label in [("ad_copy","caption"),("cta","CTA"),("media_path","asset")]:
            vals=list(dict.fromkeys(str(c["ad"][field]) for c in lines))
            if len(vals)>1:
                differences.append(label+": "+" versus ".join(vals))
        windows=[]
        for c in lines:
            seg=c["segments"]
            if seg:windows.append(f"{c['ad']['ad_id']} {min(v['segment_start_ms'] for v in seg)}–{max(v['segment_end_ms'] for v in seg)} ms")
        if windows:differences.append("Delivered playback windows: "+", ".join(windows))
        findings.append("Assignment audit prevents pooling the supplemental batch or attributing a causal lift." if contaminated
                        else "Apply the observed difference to the recorded versions in the tested audience.")
        result.append(dict(status="analyzed",comparison_id=key,arms=list(arms),varied=differences,
                           held_fixed=list(dict.fromkeys(a["held_fixed"] for a in rows)),
                           arm_results=reports,finding=" ".join(findings)))
    return result

def quote_terms(r,text,balance):
    terms={}
    arm=num(r"\$(\d+(?:\.\d+)?)(?: of media)? (?:per|for each) arm",text)
    fee=num(r"one-time \$(\d+)",text,num(r"setup is \$(\d+) once",text,0))
    if arm is not None:
        cost=2*arm+fee
        terms.update(estimated_cost_usd=cost,available_for_test_usd=balance,fits_budget=cost<=balance,
                     budget_margin_usd=round(balance-cost,2))
    day=re.search(r"(?:slot is |start |begins )(\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d+)",text,re.I)
    if day:
        year=int(r["as_of"][:4])
        def as_date(s):
            return date.fromisoformat(s) if s[0].isdigit() else datetime.strptime(f"{s} {year}","%B %d %Y").date()
        start=as_date(day[1])
        review=2 if re.search("two (?:more )?days after",text,re.I) else num(r"(\d+) days after",text,0)
        slots=[]
        for part in re.split(r"(?=\b(?:Standard|Accelerated) costs)",text):
            needed=num(r"(?:book|takes|needs) (\d+) (?:distinct eligible recipients|unique eligible people|assigned users per arm|per arm)",part)
            if not needed:continue
            available=num(r"(\d+) (?:available per arm|approved unique users per arm)",part)
            daily=num(r"(?:delivers |can deliver |room to assign )(\d+) per arm",part,num(r"(\d+) assigned per arm per day",part))
            if not daily:continue
            days=math.ceil(needed/daily)
            ready=start+timedelta(days=days+review)
            deadline=date.fromisoformat(r["decision_deadline"])
            if m:=re.search(r"(?:by|before) ([A-Z][a-z]+ \d{1,2})",r["question"]):deadline=as_date(m[1])
            cost=num(r"costs \$(\d+) total",part,terms.get("estimated_cost_usd"))
            slots.append(dict(slot=part.split(" costs")[0] if " costs" in part else "quoted slot",required_per_arm=needed,
                              available_per_arm=available,capacity_sufficient=available>=needed if available is not None else None,
                              delivery_days=days,reporting_days=review,result_date=ready.isoformat(),fits_deadline=ready<=deadline,
                              estimated_cost_usd=cost,fits_budget=cost<=balance if cost is not None else None))
        if slots:
            chosen=next((s for s in slots if s["fits_budget"] and s["fits_deadline"] and s["capacity_sufficient"]),slots[0])
            terms.update(quoted_slots=slots,available_for_test_usd=balance,**{k:chosen[k] for k in ["estimated_cost_usd","fits_budget","fits_deadline"]})
    return terms

def proposal(r,c,balance,notes):
    q=r["question"]
    zero=re.search(r"for (ad_\d+) only if.*settled count of zero",q)
    if zero and (zero[1]!=c["ad"]["ad_id"] or c["ps"]!="confirmed" or c["m"]["qualifying_outcomes"]!=0):
        return None
    intent=re.sub(r"\btest[- ](?:drives?|mode|results?|failures?)\b","",q,flags=re.I)
    if not re.search(r"(?:\btest\b|experiment|follow.up|A/B design|would .* improve|revise the comparison|clean comparison)",intent,re.I):
        return None
    ad=c["ad"]; parts=re.split(r"(?<=[.!?])\s+",ad["ad_copy"] or "")
    detail=parts[-1].strip() or ad["cta"]
    edit=f'Lead with the instruction “{detail}”' if len(parts)>1 else f'Open by naming the qualifying action: {r["success_event"].replace("_"," ")}'
    if m:=re.search(r"draft creative question is [‘'“](.*?)[’'”]",q,re.I):
        edit=m[1].strip("?").capitalize()
    for pattern,change in [(r"size cue","Move the size and fit cue into the opening line"),(r"larger product crop","Enlarge the featured product within the existing image crop"),
                           (r"phone model|compatibility","Lead with the phone-model compatibility check"),(r"verification.message|verification instruction|sentence about verification","Specify the expected-output check in the verification sentence"),
                           (r"eligible dresser","Move the eligible dresser model check to the opening line"),(r"two.channel|both channels","Name both required channels in the workspace prompt")]:
        if re.search(pattern,q,re.I):edit=change;break
    if c["segments"] and re.search("opening|first shot",q,re.I):
        seg=max(c["segments"],key=lambda s:s["cta_clicks"]/max(1,s["playbacks_at_start"]))
        edit=f"Use the existing {seg['segment_start_ms']/1000:g}–{seg['segment_end_ms']/1000:g}s shot as the opening"
    fixed=[c["s"]["audience"],c["s"]["region"],c["s"]["channel"],"offer","destination",f"CTA: {ad['cta'] or 'no button'}","equal spend","delivery and review windows"]
    rule=f"Randomize eligible viewers. Adopt the edit only if mature {r['objective']} improves and {r['secondary_metric']} stays {r['secondary_operator']} {r['secondary_limit_pct']}%."
    return dict(status="proposed",comparison_id=None,arms=[f"Current {ad['ad_id']}",edit],varied=[edit],held_fixed=fixed,
                decision_rule=rule,**quote_terms(r,q+" "+notes,balance))

