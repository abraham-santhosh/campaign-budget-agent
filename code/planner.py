import re
from comparison import tests,proposal
from decision import assess,allocate

def plan(r,packet,viewer):
    cases=assess(r,packet,viewer)
    comparisons=tests(r,packet,cases)
    # Score a repeated assigned arm from totals. A supplemental cohort with a failed
    # assignment audit cannot establish an incremental benefit for its treatment.
    by_id={c["d"]["delivery_id"]:c for c in cases}
    for test in comparisons:
        split=len(test["arm_results"])>len(test["arms"])
        for arm in test["arm_results"]:
            for did in arm["delivery_ids"]:
                c=by_id[did]
                if split and arm["arm_id"]!=test["arms"][0]:
                    c["viable"]=False
                if len(arm["delivery_ids"])>1 and r["objective"]=="cost_per_outcome":
                    cost=arm["cost_per_outcome_usd"]
                    c["rank"]=1/cost if cost else 0
                    c["viable"] &= bool(cost and arm["meets_limit"])
    alloc,balance=allocate(r,cases)
    chosen=[]
    for a in alloc:
        chosen.append(max((c for c in cases if c["viable"] and c["s"]["scope_id"]==a["scope"]["scope_id"] and c["ad"]["ad_id"]==a["ad_variant_id"]),key=lambda c:c["rank"]))
    refs={}
    def cite(key,detail):
        refs.setdefault(key,[]); detail=str(detail)
        if detail not in refs[key]:refs[key].append(detail)
    cite(r["campaign_id"],packet["brief"][1].splitlines()[0]+"; qualifying event "+r["success_event"])
    notes=[]
    for c in cases:
        d,ad,s=c["d"],c["ad"],c["s"]
        cite(s["scope_id"],f"{s['region']}, {s['audience']}, {s['channel']}, {s['language']}; eligible={s['eligible']}, scope cap={s['max_spend_usd']}.")
        cite(d["delivery_id"],f"{ad['ad_id']}: USD {d['spend_usd']} on {d['delivery_date']}; {d['clicks']} clicks on {d['impressions']} impressions.")
        for report in [c["out"],c["sec"]]:
            if report:
                detail=report.get("measurement_definition") or report.get("metric") or report.get("event")
                cite(report["report_id"],f"{detail}; {report.get('count') if 'count' in report else str(report['numerator'])+'/'+str(report['denominator'])}, reported {report['reported_on']}, settles {report.get('settles_on') or 'as reported'}.")
        if lim:=c["lim"]:
            cite(lim["limit_id"],lim["reason"]);notes.append(lim["reason"])
        cite(ad["ad_id"],f"{ad['ad_source']} creative; CTA {ad['cta']}. Copy: {ad['ad_copy']}")
        for seg in c["segments"]:
            rate=100*seg["cta_clicks"]/max(1,seg["playbacks_at_start"])
            cite(seg["segment_report_id"],f"{d['delivery_id']} played {seg['segment_start_ms']}–{seg['segment_end_ms']} ms; {rate:.2f} CTA clicks per 100 starting playbacks.")
    for a in packet["ab_tests"]:
        cite(a["comparison_id"],a["arm_id"]+" "+a["delivery_id"]+". "+a["assignment_method"])
    prose=[]
    for c,a in zip(chosen,alloc):
        m=c["m"];s=c["s"];v=m["secondary"]
        rate=f"{v['value']:g}%" if v["value"] is not None else f"worst case {v.get('worst_case_pct')}%"
        prose.append(f"Book USD {a['allocation_usd']:g} on {m['ad_variant_id']} in {s['region']} ({s['channel']}). {m['qualifying_outcomes']} qualifying outcomes on USD {m['spend_usd']:g}; {v['name']} {rate} meets {v['operator']} {v['limit']:g}%.")
        if f:=m.get("forecast"):
            prose.append(f"The signed USD {f['booking_usd']:g} block projects {f['whole_outcomes']} whole qualifying outcomes."+
                         (f" After incentive and media, projected net contribution is USD {f['net_value_usd']:g}." if "net_value_usd" in f else ""))
        elif m["primary"]["value"] is not None:
            prose.append(f"Observed {m['primary']['name'].replace('_',' ')}: {m['primary']['value']:g} {m['primary']['unit']}.")
    if balance:
        reasons=[]
        for c in cases:
            if c["s"]["eligible"] and c["ad"]["ad_source"]=="campaign":
                sec=c["m"]["secondary"]
                if sec["meets_limit"] is False:reasons.append(c["ad"]["ad_id"]+" exceeds the permitted risk or misses the quality floor")
                elif sec["meets_limit"] is None or c["ps"]!="confirmed": reasons.append(c["ad"]["ad_id"]+" needs a settled qualifying count and secondary review")
        prose.append(f"Hold USD {balance:g}. "+("; ".join(dict.fromkeys(reasons))+". " if reasons else "")+"Revisit when approved inventory, qualifying outcomes or the secondary review changes.")
    peers=[c for c in cases if c["d"]["delivery_id"] in r["question"]]
    for peer in peers:
        pc=peer["d"]; pp=[v for v in packet["outcome_reports"] if v["delivery_id"]==pc["delivery_id"]]
        for v in pp:cite(v["report_id"],f"{v['event']}={v['count']}. {v['measurement_definition'] or ''}")
        comparable=next((c for c in chosen if all(c["s"][k]==peer["s"][k] for k in ["region","channel","audience","device"])),None)
        if comparable:
            left=[v for v in pp if v["event"]=="outbound_click"]
            right=[v for v in packet["outcome_reports"] if v["delivery_id"]==comparable["d"]["delivery_id"] and v["event"]=="outbound_click"]
            matched=left and right and left[0]["measurement_definition"]==right[0]["measurement_definition"]
            if matched:
                cite(right[0]["report_id"],right[0]["measurement_definition"])
                prose.append(f"Matched paid outbound-click reporting windows support an engagement benchmark: {pc['delivery_id']} {100*left[0]['count']/pc['impressions']:.2f}% versus {100*right[0]['count']/comparable['d']['impressions']:.2f}% of impressions. This comparison cannot establish qualifying-outcome lift.")
            else:prose.append(f"{pc['delivery_id']} does not establish a matched click definition and reporting window. Use its creative as a test idea only.")
        else:prose.append(f"{pc['delivery_id']} lacks a funded match on market, audience, device and placement. Its click volume cannot justify rollout.")
    creative=[]
    clients=[c for c in cases if c["ad"]["ad_source"]=="campaign" and c["s"]["eligible"]]
    base=next(iter(chosen or clients),None)
    match=re.search(r"separate test slot in (.+?) using",r["question"],re.I)
    if match:
        base=next((c for c in chosen+clients if c["s"]["region"].lower() in match[1].lower() or match[1].lower() in c["s"]["region"].lower()),base)
    if match:=re.search(r"for (ad_\d+) only if",r["question"]):
        base=next((c for c in clients if c["ad"]["ad_id"]==match[1]),base)
    if base:
        comp=proposal(r,base,balance," ".join(dict.fromkeys(notes)))
        if comp:comparisons.append(comp)
        if comp and "estimated_cost_usd" in comp:
            prose.append(f"The proposed comparison costs USD {comp['estimated_cost_usd']:g} against USD {balance:g} available after rollout."+
                         (" It exceeds the remaining budget." if not comp["fits_budget"] else "")+
                         (" The quoted result misses the review deadline." if comp.get("fits_deadline") is False else ""))
        if re.search(r"creative|caption|opening|visual|test\b|placement review|artwork|cue|edit\b|copy\b",r["question"],re.I):
            pic=base["picture"];ad=base["ad"];quote=ad["ad_copy"] or ad["cta"]
            ref=f"{pic['reference']}; copy: “{quote}”"
            if pic.get("visual_match"):ref+=f"; closest CLIP scene description: {pic['visual_match']}"
            if base["segments"]:
                seg=base["segments"];ref+=f"; played window {min(v['segment_start_ms'] for v in seg)}–{max(v['segment_end_ms'] for v in seg)} ms"
            change=comp["varied"][0] if comp else "Retain the measured caption, artwork and "+str(ad["cta"])+" CTA."
            if base["cue"]:change+=" Placement requirement: "+base["cue"]
            if peers and "peer creative" in r["question"]:
                other=peers[0]["ad"];change+=f" Borrow the structure of {other['brand']}'s opening “{other['ad_copy'].split('.')[0]}” while retaining the client's offer."
            creative.append(dict(ad_variant_id=ad["ad_id"],element="creative for controlled test" if comp else "current creative",reference=ref,proposed_change=change))
            cite(ad["ad_id"],ref)
    if re.search(r"funnel|disagree|clicks|engagement",r["question"],re.I):
        for c in chosen[:1]:
            stages=[v for v in packet["outcome_reports"] if v["delivery_id"]==c["d"]["delivery_id"] and v["stage"]=="funnel" and v["count"] is not None]
            if stages:
                v=stages[0];cite(v["report_id"],v["event"]+" count "+str(v["count"]))
                prose.append(f"{c['ad']['ad_id']} recorded {v['count']} {v['event']} versus {c['m']['qualifying_outcomes']} qualifying outcomes. The budget follows the latter.")
    result=dict(case_id=r["case_id"],allocations_json=alloc,unallocated_budget_usd=balance,decision_metrics_json=[c["m"] for c in cases],
                creative_recommendations_json=creative,comparisons_json=comparisons,evidence_refs_json=[dict(source_id=k,detail=" ".join(v)) for k,v in refs.items()],rationale=" ".join(prose))
    trace=[{k:c[k] for k in ["m","picture","rank","cap","viable","affinity","cue"]} for c in cases]
    return result,trace

