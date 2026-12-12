import argparse
import csv
import json
from pathlib import Path
from evidence import Store,csv_rows
from planner import plan
from vision import Viewer

ROOT=Path(__file__).resolve().parent.parent
def run(data,models,requests,output,evaluation):
    rows=csv_rows(data/requests)
    store=Store(data)
    viewer=Viewer(data,models)
    evaluation.mkdir(parents=True,exist_ok=True)
    with (data/"output.csv").open(encoding="utf-8-sig",newline="") as template:
        header=next(csv.reader(template))
    tmp=output.with_suffix(".tmp")
    with tmp.open("w",encoding="utf8",newline="") as f,(evaluation/"traces.jsonl").open("w",encoding="utf8") as log:
        writer=csv.DictWriter(f,fieldnames=header)
        writer.writeheader()
        for r in rows:
            packet=store.retrieve(r)
            result,steps=plan(r,packet,viewer)
            writer.writerow({k:json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False) if k.endswith("_json") else v for k,v in result.items()})
            print(json.dumps(dict(case_id=r["case_id"],request=r,evidence=packet,inspection_and_ranking=steps,decision=result),ensure_ascii=False,separators=(",",":")),file=log)
    tmp.replace(output)
    usage=f"""# Scored inference usage

{len(rows)} requests. Local ONNX Runtime CPU inference with OpenAI CLIP ViT-B/32, Xenova quantized ONNX distribution.

| Encoder | Calls | Text input tokens | Generated tokens |
|---|---:|---:|---:|
| Text | {viewer.calls} | {viewer.tokens} | 0 |
| Image | {viewer.frames} | 0 | 0 |

Total model calls: {viewer.calls+viewer.frames}. Total language tokens: {viewer.tokens}, or {viewer.tokens/len(rows):.3f} per request. The image encoder processed {viewer.frames} frames. Both encoders return vectors. In-process caching counts each actual inference once. Estimated API charges: USD 0 total and USD 0 per request. Hardware and electricity costs are unmetered. Development-chat inference is outside the scored run.
"""
    (evaluation/"usage_report.md").write_text(usage,encoding="utf8")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--data",type=Path,default=ROOT/"dataset")
    ap.add_argument("--models",type=Path,default=ROOT/".models")
    ap.add_argument("--requests",default="marketing_requests.csv")
    ap.add_argument("--output",type=Path,default=ROOT/"output.csv")
    ap.add_argument("--evaluation",type=Path,default=ROOT/"code"/"evaluation")
    args=ap.parse_args()
    run(args.data,args.models,args.requests,args.output,args.evaluation)

