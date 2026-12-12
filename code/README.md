# Campaign budget agent

Extract the archive into the starter repository’s `code/` directory, alongside the original `dataset/`. The scored run used Python 3.13 on Windows and starter commit `44cc3a7d4938176de59dc28420d9ce95839f380a`.

## Reproduce the run

From the repository root, install the dependencies in a fresh Python environment.

```sh
python -m pip install -r code/requirements.txt
python code/main.py
python code/evaluation/main.py
```

The first run downloads the two quantized CLIP encoders and tokenizer from [Xenova’s CLIP distribution](https://huggingface.co/Xenova/clip-vit-base-patch32). The runner checks their SHA-256 hashes. For offline inference, supply the three files in a local directory and pass `--models PATH`. The command writes `output.csv` to the repository root and scored traces and usage to `code/evaluation/`. No API credentials are required.

To include the independent worked-example comparison in the evaluation report, run these additional commands from the repository root.

```sh
python code/main.py --requests sample_marketing_requests.csv --output sample_predictions.csv --evaluation sample_eval
python code/evaluation/main.py --sample sample_predictions.csv
```

## How decisions are made

1. Retrieve the campaign brief, case scopes, delivery lines, explicitly referenced peer scopes, and associated catalog entries. Filter dated reports and signed limits by the request cutoff. Retain report IDs and definitions so reviewers can reconstruct each metric.
2. Match the exact qualifying event and secondary metric. Prefer a signed reconciliation to an operational snapshot. Preserve pending counts and measured zeros. Compute performance from qualifying outcomes, observed spend and the secondary numerator and denominator.
3. Decode local images, carousel cards and video frames. A local pretrained CLIP model compares their embeddings with the creative requirement and candidate scene descriptions. Rank eligible variants using the supplied copy, placement restrictions, media and CTA. The scene labels are model estimates. They cannot establish which element caused a conversion.
4. Reconstruct completed comparisons by recorded assignment and delivery. Pool counts and spend for compatible batches, and report separate results for supplemental traffic when the audit identifies a compromised roster. Proposed experiments specify a change, fixed conditions, and the primary and protected metrics. Price and time the proposal when the request or signed slot gives usable terms.
5. Rank eligible placements on observed efficiency or net contribution. For indivisible offers, project whole outcomes and compare bookings at their quoted prices. Enforce scope, ad, capacity and parsed shared limits. Preserve the balance after rollout separately from test feasibility.

## Evaluation

The evaluator reads the serialized predictions and per-request traces, reopens the source data, resolves as-of records, and checks identity, scope and ad eligibility, citations, metric arithmetic, arm assignment, test budget, allocation caps and budget balance. The report gives a verdict for every scored case. The optional worked-example check compares exact scope, ad and amount independently of ordering. Worked answers are available only to the evaluator.

The planner uses frozen local encoders with cached embeddings and no sampling. ONNX Runtime and image decoders can produce small numerical differences across hardware. Creative interpretation, unusual wording of commercial terms, and the causal interpretation of assignment notes remain sources of error. Internal verdicts measure the listed checks. The worked examples do not validate every creative or narrative claim.

