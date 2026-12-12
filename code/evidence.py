import collections
import csv
import re
import sqlite3
from pathlib import Path

def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

class Store:
    def __init__(self, data):
        self.data = data
        self.briefs = {}
        for p in (data / "campaign_briefs").glob("*.md"):
            body = p.read_text(encoding="utf8")
            self.briefs[re.search(r'campaign_\d+', body)[0]] = (p.name, body)
        self.tables = {}
        keys = dict(case_scopes="case_id", delivery_report="scope_id", ads="ad_id",
                    outcome_reports="delivery_id", secondary_reports="delivery_id",
                    ad_limits="scope_id", ab_tests="delivery_id", video_segment_metrics="delivery_id")
        for t, key in keys.items():
            c = sqlite3.connect((data / (t+".sqlite")).resolve().as_uri()+"?mode=ro", uri=True)
            c.row_factory = sqlite3.Row
            index = collections.defaultdict(list)
            for row in c.execute("select * from "+t):
                index[row[key]].append(dict(row))
            self.tables[t] = index
            c.close()

    def retrieve(self, r):
        get = self.tables
        cutoff = r["as_of"]
        scopes = get["case_scopes"][r["case_id"]]
        references=set(re.findall(r"\bdelivery_\d+\b",r["question"]))
        if references:
            scopes=scopes+[s for s in get["case_scopes"].get(None,[]) if any(d["delivery_id"] in references for d in get["delivery_report"][s["scope_id"]])]
        delivery = [d for s in scopes for d in get["delivery_report"][s["scope_id"]] if d["delivery_date"] <= cutoff]
        packet = {"brief":self.briefs[r["campaign_id"]], "scopes":scopes, "deliveries":delivery,
                  "ads":{d["ad_id"]:get["ads"][d["ad_id"]][0] for d in delivery}}
        for t in ["outcome_reports","secondary_reports","ab_tests","video_segment_metrics"]:
            packet[t] = [v for d in delivery for v in get[t][d["delivery_id"]] if v["reported_on"] <= cutoff]
        packet["ad_limits"] = [v for s in scopes for v in get["ad_limits"][s["scope_id"]]
                               if max(v["effective_on"],v["reported_on"]) <= cutoff]
        return packet

def last(rows, date="reported_on"):
    return max(rows,key=lambda v:(v[date],v.get("reported_on",""),int(re.search(r'\d+$', v.get("report_id",v.get("limit_id","0")))[0])),default={})

def observations(r, p, d):
    did = d["delivery_id"]
    outs = [v for v in p["outcome_reports"] if v["delivery_id"]==did and v["event"]==r["success_event"] and v["stage"]=="outcome"]
    # Signed account reconciliations supersede operational estimates of the same event.
    signed = [v for v in outs if re.search(r"\bsigned\b|final unique qualifying", v["measurement_definition"] or "", re.I)
              and not re.search("placeholder|operational|unsigned",v["measurement_definition"] or "",re.I)]
    out = last(signed or [v for v in outs if not re.search("placeholder|operational",v["measurement_definition"] or "",re.I)])
    sec = last([v for v in p["secondary_reports"] if v["delivery_id"]==did and v["metric"]==r["secondary_metric"]])
    lim = last([v for v in p["ad_limits"] if v["scope_id"]==d["scope_id"] and v["ad_id"]==d["ad_id"]],"effective_on")
    return out,sec,lim

def status(report, value, cutoff):
    if not report:
        return "unavailable"
    if (report.get("settles_on") or "") > cutoff:
        return "pending" if value is None else "partial_window"
    return "unavailable" if value is None else "confirmed"

