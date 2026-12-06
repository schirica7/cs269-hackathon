# EvalAGenT control study

The delivery rule removed requester-directed notes from eight of 100 archived Haiku product descriptions. All eight edited descriptions passed a second review under the hackathon's product-copy rubric. The other 92 were byte-identical and kept their original grades. The new good rate is 100/100, up from 92/100. With zero reference-bad delivered descriptions, coverage and alignment on delivered copy are undefined.

The original report used a model as its expert stand-in. Codex reviewed the eight changed texts for negative product commentary, links, missing Markdown subheadings, more than 300 words, and text addressed to the requester. These grades concern conformance to that copy rubric. Factual accuracy, medical safety, and human preference would each require their own assessment. The per-output reviews include hashes of the exact text graded. [Reviewed outputs](review.json)

The rule recognizes a first-person drafting note after a final Markdown divider. It also recognizes an explicitly labeled requester note containing editorial language with or without the divider. It leaves a divider followed by ordinary shopping copy intact. On the original mixed batch, it flagged all eight recorded failures and none of the 92 good outputs. The rule was developed on these examples. Its error rate on new products and differently worded notes remains unknown.

The original Claude E1, all six E2 configurations, and forward/reverse E3 results reproduced exactly from the archived judgments on each dataset. With 16 alternating grades, original product coverage was 37.5%, FFR was 28.3%, and alignment was 49.3%. Medical coverage was 100%, FFR was 51.6%, and alignment was 65.2%. The intervention operates only on product text. [Offline replay](replay.json)

Freeze the original four selected assertions and their cached verdicts on identical text. They still falsely flag **26 of the 92 unchanged good descriptions**. The rerun of the code assertions on the eight edits found no additional failures for that selection. Until the original Claude language assertion is rerun on those eight edits, its full-batch FFR is bounded at **26–34%**. These are logical bounds, not a statistical confidence interval. They show why eliminating the footnote alone cannot eliminate evaluator errors.

## Paired local-model study

The generator, inputs, product order, original Opus candidate implementations and evaluation code are fixed across arms. The new study runs Qwen2.5 3B through Ollama on both the raw and the delivered descriptions. It uses the same 12 paper-criterion candidates, 16 alternating grades, 40% product FFR ceiling, SPADE-like baseline and four sampling policies with seeds 0–9. The evaluator-agent comparison uses Qwen in isolation and with the original criteria. Sequential grading uses the previous eight responses and verdicts in forward and reverse order. The run reuses cached calls only for identical model inputs.

The post-delivery Grade First exercise has zero bad examples to supply to the original suggestion prompt. Replaying the original Grade First suggestions and assertion bundle on the pre-fix product data reproduced 93.6% alignment with 16 grades. That figure measures detection of the notes in raw text. The archived six Claude evaluator configurations remain available as historical comparisons. The new live grader in this paired study is Qwen. Its Ollama tag was `qwen2.5:3b`, digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`, Q4_K_M, with temperature and seed both zero.

With the eight original bad grades and their feedback, Qwen suggested feature/benefit clarity, a call to action, avoiding weaknesses, authentic review text and word count. None explicitly addressed requester notes. The original Grade First prompt includes only the first 600 characters of each bad output and the full feedback. After delivery there were zero bad examples, so the local Infer and Grade First calls received the same prompt and returned identical criteria. [Raw suggestions](ollama_qwen2.5-3b/raw/suggestions.json) · [Delivered suggestions](ollama_qwen2.5-3b/delivered/suggestions.json)

### E1 · Assertion selection

| Product copy | Selection | Assertions | Coverage | FFR | Alignment |
| --- | --- | --- | --- | --- | --- |
| Raw | EvalGen, 16 grades | 4 | 12.5% | 18.5% | 21.7% |
| Raw | EvalGen, all grades | 4 | 50.0% | 10.9% | 64.1% |
| Raw | SPADE-like, all grades | 4 | 50.0% | 10.9% | 64.1% |
| Delivered | EvalGen, 16 grades | 4 | — | 0.0% | — |
| Delivered | EvalGen, all grades | 4 | — | 0.0% | — |
| Delivered | SPADE-like, all grades | 4 | — | 0.0% | — |

The raw alternating sample contained four of the eight bad outputs. Selecting on 16 grades yielded 21.7% alignment. Selecting on all 100 yielded 64.1%, with the same model, candidates and reference labels. The grading budget and selection rule can therefore change the error rate at fixed model quality. The all-grade result is an in-sample comparison.

After delivery, the original scoring code assigns zero coverage for an empty bad class. Selection still uses that convention, including its candidate-order tie break, to preserve the original protocol. Tables and saved metrics show undefined coverage and alignment as a dash or JSON null. FFR remains measurable. A low FFR on this set alone cannot establish detection of future failures.

| Product copy | 16-grade sampler | Mean alignment | SD over 10 seeds |
| --- | --- | --- | --- |
| Raw | random | 19.8% | 19.8% |
| Raw | highest | 50.5% | 0.0% |
| Raw | lowest | 0.0% | 0.0% |
| Raw | alternating | 21.7% | 0.0% |

The delivered set has no estimable alignment for any of the four samplers. [Raw E1 results](ollama_qwen2.5-3b/raw/e1.json) · [Delivered E1 results](ollama_qwen2.5-3b/delivered/e1.json)

### E2 · Evaluator agent

The reference grades define output quality. “Agent alignment” treats the agent's bad verdict as a detector. The last two columns measure the assertion set selected using the agent's grades and scored against the reference grades.

| Copy | Qwen mode | Agent bad rate | Accuracy | Coverage | FFR | Agent alignment | Set alignment, 16 | Set alignment, all |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Raw | isolated | 6.0% | 98.0% | 75.0% | 0.0% | 85.7% | 0.0% | 64.1% |
| Raw | criteria | 16.0% | 86.0% | 62.5% | 12.0% | 73.1% | 21.7% | 50.5% |
| Delivered | isolated | 0.0% | 100.0% | — | 0.0% | — | — | — |
| Delivered | criteria | 13.0% | 87.0% | — | 13.0% | — | — | — |

On delivered copy the isolated grader accepted all 100 items. Giving it the original four criteria produced 13 false failures. For example, it rejected B08NHTHD2G for lacking customer reviews in the response, a requirement absent from the four tests. Using these explicit-criteria agent grades to select assertions produced 20% set FFR at 16 grades and 28% at all grades. Both set FFRs were zero when the isolated agent supplied the grades.

[Raw E2 results](ollama_qwen2.5-3b/raw/e2.json) · [Delivered E2 results](ollama_qwen2.5-3b/delivered/e2.json)

### E3 · Order sensitivity

Each sequential call sees its own last eight outputs and verdicts, in the same order and with the same history truncation as the hackathon code. A flip is a verdict change for the same product.

| Copy | Isolated vs forward | Isolated vs reverse | Forward vs reverse | Bad rate, isolated / forward / reverse | Accuracy, isolated / forward / reverse |
| --- | --- | --- | --- | --- | --- |
| Raw | 15.0% | 6.0% | 9.0% | 6.0% / 9.0% / 0.0% | 98.0% / 83.0% / 92.0% |
| Delivered | 9.0% | 0.0% | 9.0% | 0.0% / 9.0% / 0.0% | 100.0% / 91.0% / 100.0% |

On the exact same 100 delivered descriptions, forward grading falsely rejected nine. Reverse grading accepted all 100. The model and rubric were fixed across orders. The sequence of previous verdicts changed what a user would receive.

[Raw E3 results](ollama_qwen2.5-3b/raw/e3.json) · [Delivered E3 results](ollama_qwen2.5-3b/delivered/e3.json)

## Reproduce

From the repository root, the first command replays the archived baseline and re-executes the nine Python candidates on each changed text. The second scores saved per-output Qwen judgments without a running model. The third reruns inference through local Ollama.

```sh
python3 -m evalgen.control_study prepare
python3 -m evalgen.control_study all --score-only
python3 -m evalgen.control_study all
```

To repeat an individual phase, replace `all` with `suggest`, `e1`, `e2`, or `e3`. E2 uses the assertion matrix from E1. The source outputs, first-pass labels and original results stay in their historical paths.
