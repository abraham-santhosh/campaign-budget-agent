import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from evidence import observations, status

def num(pattern, text, default=None):
    m = re.search(pattern, text, re.I)
    return float(m[1]) if m else default

def money_terms(r, ad, reason):
    terms = dict((a,float(v)) for v,a in re.findall(r"\$([\d.]+)\s+(?:per qualifying \w+ )?for (ad_\d+)",r["question"]))
    return terms.get(ad,num(r"contribution (?:is |of )?\$([\d.]+)",reason,float(r["outcome_value_usd"] or 0)))

def limit_ok(r, pct):
    return pct <= float(r["secondary_limit_pct"]) if r["secondary_operator"]=="<=" else pct >= float(r["secondary_limit_pct"])

def placement_cue(q, reason):
    explicit = re.search(r"shipped creative to use (.+?)[.?!]",q,re.I)
    if explicit:
        return explicit[1]
    if re.search(r"sign-off|trafficking handoff|placement is for|clearance.*render|current pickup card|placement requires|approved package",reason,re.I):
        return reason.removeprefix("Cross-check this unit against the same placement sign-off. ")
    return ""

def affinity(viewer, ad, cue, picture):
    copy = ad["ad_copy"] or ""
    asset = re.sub(r"[\d_-]+"," ",Path(ad["media_path"] or "").stem)
    dot = float(viewer.embed(cue) @ viewer.embed(f"{asset}. {copy} {ad['cta']}"))
    score = dot + picture["score"]
    if re.search(r"caption.only|no attached|text.only placement",cue,re.I):
        score += 2 if not ad["media_path"] else -2
    if ad["cta"] and ad["cta"].lower() in cue.lower():
        score += .3
    return score

def assess(r,p,viewer):
    scopes = {s["scope_id"]:s for s in p["scopes"]}
    cases = []
    q = r["question"]
    for d in p["deliveries"]:
        ad = p["ads"][d["ad_id"]]
        s = scopes[d["scope_id"]]
        out,sec,lim = observations(r,p,d)
        n = out.get("count")
        spend = d["spend_usd"]
        a,b = sec.get("numerator"),sec.get("denominator")
        pct = 100*a/b if a is not None and b else None
        ps,ss = status(out,n,r["as_of"]),status(sec,pct,r["as_of"])
        passed = limit_ok(r,pct) if ss=="confirmed" else None
        bounds = {}
        if "worst-case" in q and pct is None and b and (m:=re.search(r"(\d+) misroutes among the (\d+) adjudicated",q)):
            known,done = map(int,m.groups())
            if 0<=known<=done<=b:
                low,high = 100*known/b,100*(known+b-done)/b
                bounds=dict(best_case_pct=low,worst_case_pct=high,additional_tolerable=math.floor(b*float(r["secondary_limit_pct"])/100)-known)
                passed = limit_ok(r,high)
                ss = "partial_window"
        reason = lim.get("reason","")
        scope_cap = s["max_spend_usd"]
        cap = min(float(r["budget_usd"]),scope_cap if scope_cap is not None else math.inf,
                  lim["max_spend_usd"] if lim.get("max_spend_usd") is not None else math.inf)
        cap = cap if s["eligible"] and ad["ad_source"]=="campaign" and ad["campaign_id"]==r["campaign_id"] else 0
        if lim.get("remaining_capacity") is not None and n and spend:
            cap = min(cap,lim["remaining_capacity"]*spend/n)
        obj = r["objective"]
        unit = money_terms(r,ad["ad_id"],reason) - float(r["incentive_cost_usd"] or 0)
        block = bool(re.search("no partial blocks|full-budget alternatives|indivisible booking",q+" "+reason,re.I))
        price = lim.get("max_spend_usd")
        forecast = math.floor(price*n/spend+1e-10) if block and price and n is not None and spend else None
        forecast_net = forecast*unit-price if forecast is not None else None
        cpo = spend/n if n else None
        value = cpo if obj=="cost_per_outcome" else n
        rank = n/spend if n is not None and spend else 0
        if obj=="net_value":
            value = n*unit-spend if n is not None else None
            rank = value/spend if value is not None and spend else 0
        if block:
            rank = (forecast_net if obj=="net_value" else forecast) or 0
            if price is None or cap<price:
                cap = 0
        minimum = num(r"at least (\d+) confirmed outcomes",q,1)
        viable = bool(passed and ps=="confirmed" and n and n>=minimum and rank>0 and cap>0)
        m = dict(ad_variant_id=ad["ad_id"],scope={"scope_id":s["scope_id"]},delivery_id=d["delivery_id"],
                 spend_usd=spend,qualifying_outcomes=n,
                 primary=dict(name=obj,value=round(value,4) if value is not None else None,unit="outcomes" if obj=="max_confirmed_outcomes" else "USD",
                              status="unavailable" if value is None and ps=="confirmed" else ps),
                 secondary=dict(name=r["secondary_metric"],value=round(pct,5) if pct is not None else None,unit="percent",
                                numerator=a,denominator=b,status=ss,operator=r["secondary_operator"],limit=float(r["secondary_limit_pct"]),meets_limit=passed,**bounds))
        if forecast is not None:
            m["forecast"]=dict(booking_usd=price,whole_outcomes=forecast)
            if obj=="net_value":
                m["forecast"].update(net_value_usd=round(forecast_net,2),contribution_after_incentive_per_outcome=unit)
        segments=[v for v in p["video_segment_metrics"] if v["delivery_id"]==d["delivery_id"]]
        cue=placement_cue(q,reason)
        ms=segments[0]["segment_start_ms"] if segments else 0
        pic=viewer.inspect(ad["media_path"],ms,cue or "advertising creative for "+ad["brand"])
        score=affinity(viewer,ad,cue,pic) if cue else 0
        cases.append(dict(d=d,s=s,ad=ad,out=out,sec=sec,lim=lim,m=m,rank=rank,cap=cap,viable=viable,block=block,ps=ps,
                          picture=pic,segments=segments,cue=cue,affinity=score))
    for s in scopes:
        group=[c for c in cases if c["s"]["scope_id"]==s and c["cue"] and c["ad"]["ad_source"]=="campaign"]
        if group:
            best=max(c["affinity"] for c in group)
            for c in group:
                c["viable"] &= c["affinity"]>=best-.000001
    return cases

def allocate(r,cases):
    budget=float(r["budget_usd"])
    shared_ids=set()
    shared_left=math.inf
    shared=re.search(r"shared cap covers ([^.]+)",r["question"],re.I)
    if shared:
        shared_ids=set(re.findall(r"ad_\d+",shared[1]))
        versions=re.findall(r"shared cap published and effective on ([\d-]+) (?:is|was) \$([\d.]+)",r["question"],re.I)
        current=max(((date,float(value.rstrip("."))) for date,value in versions if date<=r["as_of"]),default=None)
        if current:
            shared_left=current[1]
    spent=Counter()
    allocated=[]
    chosen=set()
    for c in sorted(cases,key=lambda c:(c["rank"],c["m"]["qualifying_outcomes"] or 0),reverse=True):
        s=c["s"]; sid=s["scope_id"]; key=sid,c["ad"]["ad_id"]
        if not c["viable"] or key in chosen:
            continue
        capacity=s["max_spend_usd"] if s["max_spend_usd"] is not None else float(r["budget_usd"])
        room=shared_left if key[1] in shared_ids else math.inf
        amount=math.floor(100*min(c["cap"],capacity-spent[sid],budget,room)+1e-7)/100
        if amount<=0 or (c["block"] and amount!=c["lim"].get("max_spend_usd")):
            continue
        allocated.append(dict(ad_variant_id=key[1],scope={"scope_id":sid},allocation_usd=amount))
        chosen.add(key);spent[sid]+=amount;budget=round(budget-amount,2)
        if key[1] in shared_ids:
            shared_left-=amount
        if c["block"]:
            break
    return allocated,budget

