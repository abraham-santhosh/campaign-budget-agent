# Are the Campaigns Working?

A local marketing budget agent for HackerRank Orchestrate, December 2026. Given a client's objective, remaining budget and quality limit, it recommends which ad to book, where to run it and how much to spend. Every recommendation includes the delivery records behind it. When the evidence supports only part of the budget, the plan shows how much to hold.

**Explore the results** in the [500 campaign plans](output.csv), [case-by-case evaluation](code/evaluation/evaluation.md) and [inference usage report](code/evaluation/usage_report.md).

## A decision from the dataset

In the IKEA request `case_50`, the buyer had **$166** and a **12% ceiling** on rejected kit requests. One New York ad earned 28 qualifying outcomes on $91 of historical spend. Its $3.25 cost per outcome looked attractive, but 14.29% of requests were rejected. The other New York ad cost $4.33 per qualifying outcome and cleared the ceiling at 8.33%.

| Rollout decision | Amount |
|---|---:|
| Book the qualifying New York ad up to its signed limit | $47 |
| Book the eligible Chicago placement | $68 |
| Hold for a later decision | $51 |

The buyer could use $50 of the balance for a two-arm experiment. That cost appears in the proposed test. The rollout still shows $51 unallocated until the buyer commits to the experiment.

## Reproduce the predictions

Use Python 3.13 and Git. From the root of this repository, fetch the official challenge inputs at the revision used for the recorded run.

```sh
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git starter
git -C starter checkout --detach 44cc3a7d4938176de59dc28420d9ce95839f380a
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS or Linux. Then run:

```sh
python -m pip install -r code/requirements.txt
python code/main.py --data starter/dataset
python code/evaluation/main.py --data starter/dataset
```

The first run downloads the quantized CLIP text and vision encoders and tokenizer into `.models/` and verifies their SHA-256 hashes. Inference runs on CPU and requires no API key. For offline use, pass `--models PATH` to a directory containing the verified model files.

To reproduce the worked-example comparison as well:

```sh
python code/main.py --data starter/dataset --requests sample_marketing_requests.csv --output sample_predictions.csv --evaluation sample_eval
python code/evaluation/main.py --data starter/dataset --sample sample_predictions.csv
```

## How a request becomes a booking

| Component | Responsibility |
|---|---|
| [Evidence retrieval](code/evidence.py) | Resolve the campaign brief, case scopes, ads and deliveries. Select reports available by the decision date and limits both published and effective by then. |
| [Creative inspection](code/vision.py) | Decode images, carousel cards and video frames. Compare local pixels and text using CLIP ViT-B/32 through ONNX Runtime. Cache repeated inputs. |
| [Decision rules](code/decision.py) | Calculate qualifying outcomes, protected rates and net contribution. Apply eligibility, capacity and spending limits, including indivisible bookings. |
| [Experiment analysis](code/comparison.py) | Reconstruct assigned arms, check whether cohorts can be pooled and estimate future test cost and reporting time from quoted terms. |
| [Planner](code/planner.py) | Combine performance, creative and comparison evidence into allocations, an unallocated balance, citations and a rationale. |
| [Batch runner](code/main.py) | Process each request and write the predictions, per-request traces and usage report. |

## Evaluation and limits

- **500/500 scored requests** passed the implemented consistency checks, including case coverage, budget reconciliation, cited delivery evidence, secondary-rate arithmetic and completed comparison coverage.
- **37/37 worked examples** matched on ad, scope and amount. These are public reference allocations. HackerRank's hidden score is unknown.
- The scored run used **175 text-encoder calls** and **86 image-encoder calls**, with 5,079 text input tokens and zero generated tokens. Local inference incurred $0 in API charges.

The evaluator shares some retrieval helpers with the planner, so a shared interpretation error can pass both. Creative matching uses sampled frames and similarity scores. Small overlays, precise crops and unfamiliar contract wording can require closer review. Historical efficiency is also an assumption about the next booking. For a detailed audit, open the corresponding request in the [scored traces](code/evaluation/traces.jsonl) and compare its retrieved evidence with the final decision.

Challenge inputs and specification come from the [official HackerRank starter repository](https://github.com/interviewstreet/hackerrank-orchestrate-december26).
